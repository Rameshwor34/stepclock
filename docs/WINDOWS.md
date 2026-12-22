# Set up on a Windows laptop

For a laptop with an NVIDIA card. You need about 15 GB of free disk to start, and 100 GB to work comfortably. WSL and Docker are not needed.

## 1. What must be there

```powershell
winget install Python.Python.3.13
winget install ffmpeg
```

Then open a new PowerShell window, so that it finds both.

## 2. One script for the rest

In the project folder:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\setup_windows.ps1
```

It makes a private Python in `.venv`, installs PyTorch **with** GPU support, runs the tests, checks the laptop and measures the speed. The first run downloads about 3 GB.

The speed test uses the real model with random weights. They cost the same time and memory as the trained ones, so you do not need the 5 GB file for it. The result is in `data\runs\bench.json`.

| You see | It means |
|---|---|
| `ok gpu NVIDIA GeForce RTX ...` | PyTorch found the graphics card |
| `MISS gpu` | The CPU version of PyTorch is installed, or the NVIDIA driver is old. Update the driver and run the script again |
| `MISS weights` | Normal until step 3 |
| `does not fit into the memory of the GPU` | Use a smaller `--batch`. The program itself starts with 8 |

## 3. The trained model

```powershell
powershell -ExecutionPolicy Bypass -File scripts\setup_windows.ps1 -Weights
```

This gets 5.15 GB from Meta. If the download stops, run it again and it goes on where it was. `stepclock doctor` then compares the checksum.

## 4. Eight clips to look at

An open copy of eight clips from one factory needs no account. About 90 MB each:

```powershell
.venv\Scripts\activate
hf download Voxel51/Egocentric_10K_subset --repo-type dataset --include "data/factory051_worker00?_00010.mp4" --local-dir data/raw/f51
stepclock scout (Get-ChildItem data\raw\f51 -Recurse -Filter *.mp4) --every 2
```

Open the pictures in `data\scout`. A good first job takes 10 to 60 seconds, has 4 to 7 steps of 1.5 seconds or more, and every step ends with something you can see.

The full data set, Egocentric-10K, asks you to log in and accept its conditions. Only you can do that.

## Phase 0 is done when

- `stepclock features` turns a 3-minute clip into about 1,350 rows of 1,024 numbers.
- You wrote down the seconds for each clip and the peak memory for ViT-B and ViT-L.
- You have three candidate jobs with a score for each.

## If something fails

- **"running scripts is disabled":** start the script with the full line from step 2.
- **Weights refuse to load:** delete `weights\vitl.pt` and get it again.
- **A long run at night:** plug the laptop in and set Windows to never sleep. Finished parts are kept, so after a stop you run `stepclock features` again.
