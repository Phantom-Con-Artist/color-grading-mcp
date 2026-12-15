# Contributing

Thanks for helping build agentic color grading. This guide keeps contributions easy to review and results reproducible.

By participating you agree to the [Code of Conduct](CODE_OF_CONDUCT.md). Contributions are licensed under the [GNU AGPL v3.0 or later](LICENSE).

## Getting set up

1. Install the toolchain listed in the [README](README.md#local-toolchain) (RawTherapee, darktable, OpenImageIO, OpenColorIO, FFmpeg, G'MIC, libvips, ImageMagick, NumPy, scikit-image, OpenCV).
2. From the project directory, run `./grade-tool check` and confirm every tool is found.
3. Fetch the RAW test images described in [samples/raw/README.md](samples/raw/README.md) and verify them against `SHA256SUMS`. The RAW files themselves are not stored in Git.

## Ways to contribute

- **Bugs:** open an issue with the tool versions (`./grade-tool check`), the exact recipe or command, the input image (or a CC0 equivalent), and expected versus actual output.
- **Features:** open an issue first for anything beyond a small fix. Describe the grading problem it solves, not only the API.
- **New renderer backends or tools:** a backend must advertise the controls it supports so agents only choose valid edits.

## Ground rules

- Source images are read-only. Never write next to, or over, an input file.
- Every grade is a recipe: source identity, engine and version, working space, display transform, parameters, output profile. Changes that make results unreproducible will not be merged.
- Record the color space and transform stage for every measurement. Compare previews under the same display transform.
- Keep changes small and focused, one concern per pull request.
- Add or update tests. The end-to-end check uses `samples/raw/backlit-ice.ARW`; color-transform tests should also use a synthetic neutral ramp and saturated patches.
- Do not commit large binaries, RAW files, or rendered exports. Share small crops or CC0 sources instead.
- Use only images you have the right to share, with the license noted.

## Pull request process

1. Fork, then branch from `main` (`fix/…`, `feat/…`, `docs/…`).
2. Make the change and run the tests.
3. Write a commit message that says what changed and why. Sign off with `git commit -s` if you can (DCO-style), though it is not required.
4. Open a pull request describing the change, how you tested it, and any measurements or before/after previews.
5. A maintainer will review. Address feedback by pushing new commits; avoid force-pushing during review.

## Reporting security issues

Do not open a public issue. Use GitHub's private vulnerability reporting for this repository.
