# When Does a Chase Turn?

Ball-by-ball cricket win probabilities with a coordinated dashboard, M1 state heatmap, M2/M3 trajectories, and paired phase comparisons for T20 and one-day matches.

## Run locally

Extract the complete ZIP. Open PowerShell in the folder containing `run.py`:

```powershell
py run.py serve
```

Open http://127.0.0.1:8000 and keep PowerShell running. Press Ctrl+C to stop. On Windows, `start.bat` runs the same command. Only Python's standard library is needed to serve the prebuilt app. On macOS/Linux use `python3` instead of `py`.

The `docs` and `src` folders must sit directly beside `run.py`. The dashboard can also be served independently:

```powershell
py -m http.server 8000 --bind 127.0.0.1 --directory docs
```

## Publish on GitHub Pages

1. Create a new public GitHub repository named `cricket-chase-turns`. Leave README, license and gitignore initialization unchecked.
2. Install Git if needed. In the extracted project folder, run the commands below, replacing YOUR_USERNAME with your GitHub username.

```powershell
git init
git add .
git commit -m "Add cricket chase dashboard"
git branch -M main
git remote add origin https://github.com/YOUR_USERNAME/cricket-chase-turns.git
git push -u origin main
```

3. In the repository, open Settings > Pages. Select Deploy from a branch, choose main and /docs, then Save.
4. Wait for the Pages deployment to finish. Settings > Pages displays the live URL, normally https://YOUR_USERNAME.github.io/cricket-chase-turns/.

No Python server or build step is needed on GitHub Pages. The complete browser app is in `docs`. Its assets use relative paths. The included `.gitignore` keeps processed analysis inputs out of Git, while the ready-to-use browser data stays included. Use Git to push the extracted files; do not upload the ZIP itself.

For later changes:

```powershell
git add .
git commit -m "Update dashboard"
git push
```

Official instructions: https://docs.github.com/en/pages/getting-started-with-github-pages/configuring-a-publishing-source-for-your-github-pages-site

## Analysis and checks

The ZIP includes source code, fitted models, saved predictions, processed analysis inputs and tests. Install the pinned dependencies only when running analysis:

```powershell
py -m pip install -r requirements.txt
py -m unittest discover -s tests
py run.py verify
py run.py phase
```

`phase` recomputes comparisons from saved full-precision predictions. `export` regenerates browser data from processed inputs and saved results. `train` refits models. `build` and `prepare` additionally require the original Cricsheet archive, which is not included in this compact package. Supply it with `--archive PATH`. The frozen input's checksum, cutoff and source URL are recorded in `results/source.json`; a newly downloaded archive can differ. Processed inputs are included in this ZIP but are intentionally excluded from Git by `.gitignore`.

## Models and interpretation

M1 uses regularized logistic regression on match resources and simple transformations. It provides a state-only baseline and smooth what-if surface. M2 and M3 use histogram gradient boosting to capture nonlinear relationships and interactions. M2 adds team and scoring context; M3 adds historical player profiles and current-innings batter experience. M2 and M3 share a tuning procedure but can select different settings. M1 versus M2 changes both features and learner.

The strongest observed M3 log-loss improvement occurs in the powerplay for both formats. T20 death-over log loss favors M2. Phase intervals use 1,000 paired whole-match bootstrap draws. Later phases include only unfinished chases. These exploratory comparisons evaluate the combined player features, not an isolated causal effect of historical records. More detail and phase data downloads are in the app's Models & methods panel.

## Data and licenses

Match data: Cricsheet, https://cricsheet.org/, licensed under ODC-BY 1.0: https://opendatacommons.org/licenses/by/1-0/.

Design references: iTTVis, https://doi.org/10.1109/TVCG.2017.2744218; OBTracker, https://doi.org/10.1109/TVCG.2022.3209373.

Bundled D3 and fonts retain their license files in `docs/vendor`.
