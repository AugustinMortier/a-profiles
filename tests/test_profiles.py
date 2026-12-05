import json

import aprofiles as apro
import pytest
import xarray as xr
import numpy as np


# arrange test
@pytest.fixture
def subaltitude_profiles():
    path = "examples/data/E-PROFILE/L2_0-20000-001492_A20210909.nc"
    profiles = apro.reader.ReadProfiles(path).read()
    # subset altitude to make calculation quicker
    profiles.data = profiles.data.sel(altitude=slice(0, 1000))
    return profiles


@pytest.fixture
def subtime_profiles():
    path = "examples/data/E-PROFILE/L2_0-20000-001492_A20210909.nc"
    profiles = apro.reader.ReadProfiles(path).read()
    # subset time to make calculation quicker
    datetime1 = np.datetime64("2021-09-09T14:00:00")
    datetime2 = np.datetime64("2021-09-09T16:00:00")
    profiles.data = profiles.data.sel(time=slice(datetime1, datetime2))
    return profiles


# test class
class TestProfilesData:
    def test_get_lowest_clouds_with_zero_one_and_multiple_gates(self):
        data = xr.Dataset(
            {"clouds": (("time", "altitude"), [
                [False, False, False, False],
                [False, False, True, False],
                [False, True, False, True],
                [True, False, False, False],
            ])},
            coords={"time": range(4), "altitude": [100., 200., 300., 400.]},
        )
        profiles = apro.profiles.ProfilesData(data)
        np.testing.assert_allclose(
            profiles._get_lowest_clouds(), [np.nan, 300., 200., 100.], equal_nan=True
        )

    def test_snr(self, subaltitude_profiles):
        subaltitude_profiles.snr()
        snr = subaltitude_profiles.data.snr
        # test types
        assert type(snr) is xr.core.dataarray.DataArray
        assert type(snr.data) is np.ndarray
        # test values
        # assert np.mean(snr.data) == 8.236267199712106

    @pytest.mark.parametrize("step", [0, 1, 4, 10])
    def test_snr_matches_single_gate_calculation(self, step):
        data = np.array([
            [1., 2., 3., 4., 5., 6., 7.],
            [np.nan, 2., np.nan, 2., 2., np.nan, np.nan],
            [np.nan] * 7,
        ])
        profiles = apro.profiles.ProfilesData(
            xr.Dataset({"signal": (("time", "altitude"), data)})
        )
        profiles.snr(var="signal", step=step)
        expected = np.array([
            [apro.utils.snr_at_iz(row, iz, step) for iz in range(len(row))]
            for row in data
        ])
        np.testing.assert_allclose(profiles.data.snr.data, expected, equal_nan=True)

    def test_gaussian_filter(self, subaltitude_profiles):
        filter = subaltitude_profiles.gaussian_filter(
            sigma=0.25, var="attenuated_backscatter_0"
        )
        # test attributes
        assert filter.data.attenuated_backscatter_0.attrs["gaussian_filter"] == 0.25
        # test values
        # assert np.mean(filter.data.attenuated_backscatter_0.data) == 22.678106250188538

    def test_time_avg(self, subaltitude_profiles):
        avg_profiles = subaltitude_profiles.time_avg(10, var="attenuated_backscatter_0")
        # test attributes
        assert (
            avg_profiles.data.attenuated_backscatter_0.attrs["time averaged (minutes)"]
            == 10
        )

    def test_extrapolate_below(self, subaltitude_profiles):
        extrap_profiles = subaltitude_profiles.extrapolate_below(
            var="attenuated_backscatter_0", z=150, method="cst"
        )
        # test attributes
        assert (
            extrap_profiles.data.attenuated_backscatter_0.attrs[
                "extrapolation_low_layers_altitude_agl"
            ]
            == 150
        )
        assert (
            extrap_profiles.data.attenuated_backscatter_0.attrs[
                "extrapolation_low_layers_method"
            ]
            == "cst"
        )
        # test if single value for 5 first indexes
        assert (
            len(np.unique(extrap_profiles.data.attenuated_backscatter_0.data[0][0:5]))
            == 1
        )

    def test_range_correction(self, subaltitude_profiles):
        range_correc_profiles = subaltitude_profiles.range_correction(
            var="attenuated_backscatter_0"
        )
        # test attributes
        assert (
            range_correc_profiles.data.attenuated_backscatter_0.attrs[
                "range correction"
            ]
            is True
        )
        assert (
            range_correc_profiles.data.attenuated_backscatter_0.attrs["units"] is None
        )

    def test_desaturate_below(self, subtime_profiles):
        desaturate_profiles = subtime_profiles.desaturate_below(
            var="attenuated_backscatter_0", z=4000.0
        )
        # test attributes
        assert (
            desaturate_profiles.data.attenuated_backscatter_0.attrs["desaturated"]
            == "True"
        )

    def test_clouds(self, subtime_profiles):
        extrap_profiles = subtime_profiles.extrapolate_below(z=150.0)
        extrap_profiles.clouds()
        clouds = extrap_profiles.data.clouds
        # test types
        assert type(clouds) is xr.core.dataarray.DataArray
        assert type(clouds.data[0][0]) is np.bool_

    def test_foc(self, subtime_profiles):
        subtime_profiles.foc()
        foc = subtime_profiles.data.foc
        # test types
        assert type(foc) is xr.core.dataarray.DataArray

    def test_pbl(self, subtime_profiles):
        extrap_profiles = subtime_profiles.extrapolate_below(z=150.0)
        extrap_profiles.pbl(under_clouds=False)
        pbl = extrap_profiles.data.pbl
        # test types
        assert type(pbl) is xr.core.dataarray.DataArray
        # test values
        assert np.nanmean(pbl.data) > 1400 and np.nanmean(pbl.data) <= 1600

    def test_inversion(self, subtime_profiles):
        extrap_profiles = subtime_profiles.extrapolate_below(z=150.0)
        # test forward method
        extrap_profiles.inversion(method="forward", remove_outliers=True)
        ext = extrap_profiles.data.extinction
        aod = extrap_profiles.data.aod
        lr = extrap_profiles.data.lidar_ratio
        # test types
        assert type(ext) is xr.core.dataarray.DataArray
        assert type(aod) is xr.core.dataarray.DataArray
        assert type(lr) is xr.core.dataarray.DataArray
        # test values
        # assert np.round(np.nanmean(ext.data),5) == 0.0165
        # assert np.round(np.nanmean(aod.data),5) == 0.09902
        # assert np.round(np.nanmean(lr.data),3) == 50.0
        # test backward method
        extrap_profiles.inversion(method="backward", remove_outliers=True)
        ext = extrap_profiles.data.extinction
        aod = extrap_profiles.data.aod
        lr = extrap_profiles.data.lidar_ratio
        # test types
        assert type(ext) is xr.core.dataarray.DataArray
        assert type(aod) is xr.core.dataarray.DataArray
        assert type(lr) is xr.core.dataarray.DataArray
        # test values
        # assert np.round(np.nanmean(ext.data),5) == 0.03155
        # assert np.round(np.nanmean(aod.data),5) == 0.17234
        # assert np.round(np.nanmean(lr.data),3) == 50.0

    def test_backward_inversion_without_reference(self, subtime_profiles, monkeypatch):
        monkeypatch.setattr(apro.retrieval.extinction, "get_iref", lambda *args: None)
        subtime_profiles.inversion(method="backward")
        assert np.isnan(subtime_profiles.data.z_ref.data).all()
        assert np.isnan(subtime_profiles.data.extinction.data).all()

    @pytest.mark.parametrize("use_default", [True, False])
    def test_inversion_config_provenance(self, subtime_profiles, monkeypatch, use_default):
        monkeypatch.setattr(apro.retrieval.extinction, "get_iref", lambda *args: None)
        config = {"use_default": use_default, "attributes": {"mec": None}}
        subtime_profiles.inversion(
            method="backward",
            mass_conc=False,
            apriori={"lr": 50.0, "use_cfg": True, "cfg": config},
        )
        assert json.loads(subtime_profiles.data.attrs["apriori_config"]) == config
        assert "cfg" not in subtime_profiles.data.lidar_ratio.attrs

        subtime_profiles.inversion(method="backward", mass_conc=False)
        assert "apriori_config" not in subtime_profiles.data.attrs

    def test_plot(self, subtime_profiles):
        # data processing
        subtime_profiles.extrapolate_below(z=150, inplace=True)
        subtime_profiles.clouds()
        subtime_profiles.foc(zmin_cloud=200)
        subtime_profiles.pbl(zmin=200, zmax=3000, under_clouds=True)
        # call plotting functions
        subtime_profiles.plot(
            show_foc=True,
            show_clouds=True,
            show_pbl=True,
            vmin=1e-1,
            vmax=1e2,
            log=True,
            show_fig=False,
        )
        subtime_profiles.plot(
            datetime=np.datetime64("2021-09-09T21:20:00"),
            show_foc=True,
            show_clouds=True,
            show_pbl=True,
            show_fig=False,
        )
        subtime_profiles.plot(var="calibration_constant_0", show_fig=False)

    def test_write(self, subtime_profiles):
        # call writing function
        pass
