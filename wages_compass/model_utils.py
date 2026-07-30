import functools
from collections import OrderedDict
from typing import Dict, Union

import dask.array as da
import numpy as np
import polars as pl
import tensorflow as tf
import tensorflow_probability as tfp

tfd = tfp.distributions
tfb = tfp.bijectors


def get_feature_tensor(data, col_period, col_area, col_feature, is_posterior):
    """

    :param data:
    :param col_period:
    :param col_area:
    :param col_feature:
    :param is_posterior:
    :return:
    """
    feature_array = (
        data
        # clean data and impute nulls with the mean or median when standardized
        .with_columns(pl.col(col_feature).fill_null(strategy="zero"))
        .select(
            [
                col_period,
                col_area,
                col_feature,
            ]
        )
        # just a safe guard before reshaping, the dataframe should already be unique by these two columns
        .unique(subset=[col_period, col_area])
        # Shape transform for the modeling in tensorflow_probability
        .to_pandas()
        .sort_values(
            [
                col_area,
                col_period,
            ]
        )
        .set_index(
            [
                col_period,
                col_area,  #  this must be listed second for the next operation to work correctly
            ]
        )
        # moves from long to wide format using the col_area for column names
        .unstack(level=-1)
        # shape = (n_periods,
        .to_numpy()[:, :, np.newaxis]
    )

    feature_tensor = tf.convert_to_tensor(value=feature_array, dtype=tf.float32)

    return feature_tensor


def get_fourier_components(
    t_base: np.ndarray,
    n_locations: int,
    n_val: int,
    periodicity: int,
    n_components: int,
):
    """
    :param t_base: example = (np.arange(n_periods)/n_periods)[:, np.newaxis] -- shape is (n_periods, 1)
    :param n_locations:
    :param n_val:
    :param periodicity: How often we think the pattern repeats, if each period is a day, then this would be 7 for
        day of the week seasonality and it would be 365.25 for time of the year seasonality.
    :param n_components: For each component, we fit a weight to the sine and cosine of that component,
        then all the components are added together to get the seasonal curve for what ever we at trying to
        measure. Using 3 components works well for seasonal patterns that repeat every 7 rows (day of the week
        for day by day data) and 10 works fairly well for patterns that repeat every 365.25 rows (yearly for
        day by day data)
    :return:
    """
    n_param = np.arange(n_components)[np.newaxis, :] + 1
    p_param = periodicity / len(t_base)
    internals = (2 * np.pi * n_param * t_base) / p_param
    fourier_components = np.concatenate((np.cos(internals), np.sin(internals)), axis=1)

    # fourier_components_train.shape: (n_dates_in_train, n_locations, n_components*2)
    fourier_components_train = np.repeat(
        a=fourier_components[:-n_val, np.newaxis, :], repeats=n_locations, axis=1
    )
    fourier_components_val = np.repeat(
        a=fourier_components[-n_val:, np.newaxis, :], repeats=n_locations, axis=1
    )

    if n_locations > 1:
        assert (
            fourier_components_train[:, 0, :] == fourier_components_train[:, 1, :]
        ).all()

    fourier_components_train = tf.convert_to_tensor(
        value=fourier_components_train, dtype=tf.float32
    )
    fourier_components_val = tf.convert_to_tensor(
        value=fourier_components_val, dtype=tf.float32
    )

    return fourier_components_train, fourier_components_val


def y_variable_distribution_prophet(
    # data
    i_trend: tf.Tensor,
    t_trend_train: tf.Tensor,
    changepoints_trend: tf.Tensor,
    fourier_components_yearly_train: tf.Tensor,
    holiday_dummies_train: tf.Tensor,
    # config
    is_cov: bool,
    # distributions ------------------------
    # trend
    b0_trend: tfd.MultivariateNormalDiag = None,
    b1_trend: tfd.MultivariateNormalDiag = None,
    b2_trend: tfd.MultivariateNormalDiag = None,
    # seasonal yearly
    seasonal_yearly_weights: Union[tfd.MultivariateNormalDiag, float] = tf.constant(
        value=0, dtype=tf.float32
    ),
    # holiday
    holiday_weights: Union[tfd.MultivariateNormalDiag, float] = tf.constant(
        value=0, dtype=tf.float32
    ),
    # aleatoric_error
    aleatoric_error: Union[tfd.WishartTriL, tfd.HalfNormal] = None,
):
    # trend
    intercept_trend = b0_trend + tf.math.reduce_sum(
        input_tensor=(b2_trend * i_trend * (-1 * changepoints_trend)),
        axis=2,
        keepdims=True,
    )
    slope_trend = b1_trend + tf.math.reduce_sum(
        input_tensor=(b2_trend * i_trend),
        axis=2,
        keepdims=True,
    )

    trend = intercept_trend + slope_trend * t_trend_train

    # seasonal yearly
    seasonal_yearly = tf.reduce_sum(
        input_tensor=(seasonal_yearly_weights * fourier_components_yearly_train),
        axis=2,
        keepdims=True,
    )

    # holiday
    holiday = tf.reduce_sum(
        input_tensor=(holiday_dummies_train * holiday_weights),
        axis=2,
        keepdims=True,
    )

    loc = tf.squeeze(trend + seasonal_yearly + holiday)

    if is_cov:
        y_distribution = tfd.MultivariateNormalTriL(
            loc=loc,
            scale_tril=aleatoric_error,
            name="y_variable",
        )
    else:
        y_distribution = tfd.MultivariateNormalDiag(
            loc=loc,
            scale_diag=aleatoric_error,
            name="y_variable",
        )

    return y_distribution


def get_joint_distribution_model_prophet(
    data_dict: Dict,
):
    """
    t_base: example = (np.arange(n_periods)/n_periods)[:, np.newaxis] -- shape is (n_periods, 1)
    t_trend: tf.converet_to_tensor(
        value=np.repeat(t_base, repeats=n_locations, axis=1)[:, :, np.newaxis] # shape=(n_periods, n_locations, n_vars),
        dtype=tf.float32,
    ) # in this case n_vars is n_components
    n_changepoints_trend: how often do you want the trend to change? Every month, every quarter, etc.
    changepoints_trend: np.linspace(start=0, stop=1, num=n_changepoints_trend + 2)[1:-1][np.newaxis, np.newaxis, :] # +2 drops the zero and 1 and just gets points on the line t_trend where we want changes
    i_trend: tf.cast(
        x=tf.math.greater(t_trend, changepoints_trend),
        dtype=tf.float32,
    )
    :param data_dict:
    :return:
    """
    fourier_scale_prior = 1.0 / 4

    n_locations = tf.cast(x=data_dict["n_locations"], dtype=tf.int32)
    n_changepoints_trend = tf.cast(x=data_dict["n_changepoints_trend"], dtype=tf.int32)
    n_components_yearly = tf.cast(x=data_dict["n_components_yearly"], dtype=tf.int32)
    n_holidays = tf.cast(x=data_dict["n_holidays_train"], dtype=tf.int32)

    y_variable_dist = functools.partial(
        y_variable_distribution_prophet,
        i_trend=data_dict["i_trend"],
        t_trend_train=data_dict["t_trend_train"],
        changepoints_trend=data_dict["changepoints_trend"],
        fourier_components_yearly_train=data_dict["fourier_components_yearly_train"],
        holiday_dummies_train=data_dict["holiday_dummies_train"],
        is_cov=data_dict["is_cov"],
    )

    dists_seasonality = OrderedDict(
        b0_trend_prior=tfd.HalfCauchy(loc=0.0, scale=1.0, name="b0_trend_prior"),
        b0_trend=lambda b0_trend_prior: tfd.MultivariateNormalDiag(
            loc=tf.zeros(shape=(1, n_locations, 1)),
            scale_diag=tf.ones(shape=(1, n_locations, 1)) * b0_trend_prior,
            name="b0_trend",
        ),
        # goal of prior is to push the initial slope to zero
        b1_trend_prior=tfd.Exponential(rate=100.0, name="b1_trend_prior"),
        b1_trend=lambda b1_trend_prior: tfd.MultivariateNormalDiag(
            loc=tf.zeros(shape=(1, n_locations, 1)),
            scale_diag=tf.ones(shape=(1, n_locations, 1)) * b1_trend_prior,
            name="b1_trend",
        ),
        # slope changes
        b2_trend_prior=tfd.Exponential(rate=1.0, name="b2_trend_prior"),
        b2_trend=lambda b2_trend_prior: tfd.MultivariateNormalDiag(
            loc=tf.zeros(shape=(1, n_locations, n_changepoints_trend)),
            scale_diag=tf.ones(shape=(1, n_locations, n_changepoints_trend))
            * b2_trend_prior,
            name="b2_trend",
        ),
        # seasonality
        seasonaly_yearly_weights_prior=tfd.HalfNormal(
            scale=fourier_scale_prior / 2,
            name="seasonal_yearly_weights_prior",
        ),
        seasonal_yearly_weights=lambda seasonal_yearly_weights_prior: tfd.MultivariateNormalDiag(
            loc=tf.zeros(shape=(1, n_locations, n_components_yearly * 2)),
            scale_diag=tf.ones(shape=(1, n_locations, n_components_yearly * 2)),
            name="seasonal_yearly_weights",
        ),
    )

    dists_holiday = OrderedDict(
        holiday_weights_prior=tfd.HalfNormal(
            scale=1.0,
            name="holiday_weights_prior",
        ),
        holiday_weights=lambda holiday_weights_prior: tfd.MultivariateNormalDiag(
            loc=tf.zeros(shape=(1, n_locations, n_holidays)),
            scale_diag=tf.ones(shape=(1, n_locations, n_holidays))
            * holiday_weights_prior,
            name="holiday_weights",
        ),
    )

    model = OrderedDict({**dists_seasonality, **dists_holiday})
    model["aleatoric_error"] = tfd.HalfNormal(
        scale=tf.ones(shape=n_locations, dtype=tf.float32) * 5.0,
        name="aleatoric_error",
    )

    model["volume"] = (
        lambda b0_trend,
        b1_trend,
        b2_trend,
        seasonal_yearly_weights,
        holiday_weights,
        aleatoric_error: y_variable_dist(
            b0_trend=b0_trend,
            b1_trend=b1_trend,
            b2_trend=b2_trend,
            seasonal_yearly_weights=seasonal_yearly_weights,
            holiday_weights=holiday_weights,
            aleatoric_error=aleatoric_error,
        )
    )

    joint_distribution_model = tfd.JointDistributionNamed(
        model=model,
        use_vectorized_map=True,
        batch_ndims=0,
    )

    return joint_distribution_model


def get_b2(
    b1_inp: Union[np.ndarray, tf.Tensor],
    h_inp: Union[np.ndarray, tf.Tensor],
    posterior=False,
):
    b2_out = tf.cast(
        x=tf.concat(values=[(-1) * b1_inp, (-1) * h_inp], axis=-1),
        dtype=tf.float32,
    )
    b2_out = tf.experimental.numpy.diff(a=b2_out, n=1, axis=-1)
    if posterior:
        b2_out = b2_out.numpy()

    return b2_out


def get_piecewise_contribution(
    piece_b1,
    piece_h,
    x_var,
    changepoints,
    is_short_clean,
    is_long_clean,
):
    is_clean = is_short_clean * is_long_clean

    i_tens = tf.cast(x=x_var > changepoints, dtype=tf.float32)
    piece_b2 = get_b2(b1_inp=piece_b1, h_inp=piece_h, posterior=False)

    slope = (
        # the negative 1 below will make the slope negative, downward
        (-1 * piece_b1 * is_clean)
        * tf.math.reduce_sum(
            input_tensor=piece_b2 * is_clean * i_tens, axis=3, keepdims=True
        )
    )

    intercept = tf.math.reduce_sum(
        input_tensor=(piece_b2 * is_clean * i_tens * (-1 * changepoints)),
        axis=3,
        keepdims=True,
    )

    # ensure curves intersect the y-axis at x=0
    date_idx = tf.reshape(
        tensor=tf.cast(tf.squeeze(tf.argmin(tf.abs(x_var), axis=0)), tf.int32),
        shape=[-1],
    )
    location_idx = tf.repeat(
        input=tf.range(x_var.shape[1]),
        repeats=x_var.shape[2],
    )
    level_2_idx = tf.tile(
        input=tf.range(x_var.shape[2]), multiples=tf.constant([x_var.shape[1]])
    )
    b0_idx = tf.stack([date_idx, location_idx, level_2_idx], axis=1)
    piece_b0 = tf.reshape(
        tensor=tf.gather_nd(params=intercept, indices=b0_idx),
        shape=[1, x_var.shape[1], x_var.shape[2], 1],
    )
    contribution_by_level_2 = (intercept - piece_b0 + slope * x_var) * is_clean
    contribution = tf.reduce_sum(
        input_tensor=contribution_by_level_2,
        axis=2,
        keepdims=True,
    )
    return contribution


def y_distribution_piecewise(
    changepoints: tf.Tensor,
    x_short: tf.Tensor,  # shortterm
    x_long: tf.Tensor,
    # QA data for learning
    is_x_short_clean: tf.Tensor,
    is_x_long_clean: tf.Tensor,
    # config
    is_cov: bool,
    # distributions
    b1_short: tfd.HalfCauchy = None,
    h_short: tfd.HalfCauchy = None,
    b1_long: tfd.HalfCauchy = None,
    h_long: tfd.HalfCauchy = None,
    scale_prior: Union[tfd.WishartTriL, tfd.HalfCauchy] = None,
):
    """
    shape = (n_dates, n_locations, n_level_2, n_changepoints)
    """
    contribution_short = get_piecewise_contribution(
        piece_b1=b1_short,
        piece_h=h_short,
        x_var=x_short,
    )

    contribution_long = get_piecewise_contribution(
        piece_b1=b1_long,
        piece_h=h_long,
        x_var=x_long,
    )

    contributions = (
        (contribution_short + contribution_long) * is_x_short_clean * is_x_long_clean
    )

    if is_cov:
        y_distribution = tfd.MultivariateNormalTriL(
            loc=contributions,
            scale_tril=scale_prior,
            name="y_variable",
        )
    else:
        y_distribution = tfd.MultivariateNormalDiag(
            loc=contributions,
            scale_diag=scale_prior,
            name="y_variable",
        )

    return y_distribution


def get_posterior(
    n_samples,
    n_chains,
    n_areas,
    tf_data,
    samples,
    print_shapes,
):
    # Data used for training
    variable_names = [
        "i_trend",
        "changepoints_trend",
        "t_trend",
        "fourier_components",
    ]
    variable_data = {
        variable_name: da.from_array(
            x=variable_data.numpy()[
                np.newaxis,
                :,
                :,
                :,
            ],
            chunks=(-1, -1, 1, -1),
        )
        for variable_name, variable_data in tf_data.items()
        if variable_name in variable_names
    }

    # Samples
    posterior_priors = {
        variable_name: da.from_array(
            x=sample.numpy().reshape([int(n_chains * n_samples), 1, 1, 1]),
            chunks=(
                -1,
                -1,
                1,
                -1,
            ),
        )
        for variable_name, sample in samples.items()
        if "prior" in variable_name
    }
    posterior_weights = {
        variable_name: da.from_array(
            x=sample.numpy().reshape([int(n_chains * n_samples), 1, n_areas, -1]),
            chunks=(-1, -1, 1, -1),
        )
        for variable_name, sample in samples.items()
        if "prior" not in variable_name
    }

    posterior = {**posterior_priors, **posterior_weights, **variable_data}

    if print_shapes:
        for variable_name in posterior.keys():
            print(f"{variable_name}.shape: {posterior[variable_name].shape}")

    return posterior
