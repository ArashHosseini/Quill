# Contributing

Run the checks in [README.md](README.md#verification) from a clean checkout. For rendering changes, state the platform, GPU, driver, active reconstruction mode and tests run. Include a small synthetic example for changes to face tracking or companion activity.

Contribute only code and assets that you can license for distribution. Keep upstream notices intact and identify modifications to third-party files. For an asset change, record the source, creator, license, processing and affected files in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). Update the relevant SHA-256 entries in [ASSETS.sha256](ASSETS.sha256) after reviewing the diff.

Use synthetic chat events and recordings for fixtures. Do not commit credentials, private messages, user takes, screenshots of real conversations, local SDKs or compiled bridges. Keep new source files under the project's Apache 2.0 terms unless another license is explicitly documented.

Keep [RELEASE_FILES.txt](RELEASE_FILES.txt) sorted with one project-relative path per line, including the list itself. Review every addition before allowing it into the Windows app folder. Run the [desktop workflow](.github/workflows/desktop.yml) on Windows and Linux. The optional portable build and NVIDIA bridge link checks are manual workflow inputs. Test the GPU on an actual desktop with `--diagnose` and report any fallback.
