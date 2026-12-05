# Writing

:material-file-send:{ style="text-align: center; font-size: xx-large; display: block; }

This module is used to write data from an instance of the [`ProfilesData`](../data_classes/#profilesdata) class as a NetCDF file.

When a priori configuration provenance is provided, the global `apriori_config`
attribute contains it as JSON. It describes the configuration used for the
file's retrieval, including the lidar ratio and, when provided, the `ifs` MEC.
It replaces the former `lidar_ratio:cfg` attribute. The configuration is assumed
to be constant for the file.

::: aprofiles.io.write_profiles