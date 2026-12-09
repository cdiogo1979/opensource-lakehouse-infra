# Vendored Metabase driver

`starrocks.metabase-driver-v1.2.0.jar` is the community StarRocks driver for Metabase,
release v1.2.0 of https://github.com/StarRocks/metabase-driver (Apache-2.0), downloaded
unchanged. `SHA256SUMS` holds its SHA-256; the image build fails if the jar differs.

To upgrade: download the new release jar, replace the file, update `SHA256SUMS` and the
file name in `../Dockerfile`, and run the Metabase tests (`tests/metabase/`).
