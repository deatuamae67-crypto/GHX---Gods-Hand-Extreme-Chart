# GHX standalone distribution — v0.45 development snapshot

The Python package and native CLI are independent of any game engine.
These are CI build artifacts, not a public release or a claim of record
list eligibility. No project license has been selected in this repository;
public redistribution is gated on an explicit licensing decision and
dependency notice review. Do not infer a new license from packaging.

## Python

Python 3.10+ and zstandard 0.25.0. Build with the pinned setuptools/wheel
requirements in pyproject.toml. Install the locally built wheel in a
fresh virtual environment:

    python -m pip install dist/ghx_chart-0.45.0-py3-none-any.whl
    ghx-tool --version
    ghx-paged pack chart.json chart.ghx --profile fast --compact-blocks
    ghx-tool validate chart.ghx
    ghx-tool unpack chart.ghx restored.json

The unified ghx-tool supports ordinary revisions 1–8; pass --embedded
for a verified GHXH envelope. The exporter streams section skeletons
and explicit ordered records, preserving values and duplicates. It does
not materialize the complete section-paged chart and refuses to overwrite
existing output. Whitespace and numeric spelling may differ as with the
reference JSON exporter. Specialized commands retain their existing
revision-specific contracts.

## Native

CMake install provides bin/ghx-native (or ghx-native.exe) and documentation.
CI builds Linux and Windows x64 snapshots. Linux requires the documented
distribution runtime libraries; Windows includes non-system runtime DLLs
from the selected MSYS2 UCRT64 toolchain. A DLL audit and actual run with
the toolchain directory removed from PATH are required. No claim is made
of support for Windows 7, arbitrary Linux distributions, macOS or ARM.

## Reproducibility

Archive assembly uses sorted filenames, fixed ZIP timestamps and SHA-256
manifest entries. This establishes deterministic packaging for identical
input bytes, not bit-identical binaries across independent compiler or
dependency versions. Build metadata and dependency inventories accompany
the artifacts. The wheel is tested after installation in a separate
environment and outside the repository. No public release is created.

The `GHX standalone distribution snapshot` workflow produces wheel/sdist and native ZIPs, verifies SHA-256 manifests, repeats ZIP assembly, installs the wheel outside the checkout and exercises nine commands, all eight ordinary revisions, GHXH, duplicate notes, exact values and rollback. Linux ZIPs use system shared libraries; Windows ZIPs resolve non-system DLL imports recursively. The CI snapshot is not a licensed public release; no PyPI publication or GitHub release is performed.
