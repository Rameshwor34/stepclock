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

This gets 5.15 GB from Meta. If the download stops, run it again and it goes on where it was. **This computer** on the page has a button that does the same. The script then compares the checksum and writes `weights\vitl.small.pt`, about 0.6 GB, with only the part that the program uses. The big file is not needed after that.

To start the program, double-click `Stepclock.cmd` in the project folder. It opens in a window of its own, and closing that window stops it. The window appears at once and says what it is loading. The first start takes longest. If something still runs, it asks first. Messages go to `stepclock.log` in the same folder. An older Windows without WebView2 shows the page in your browser instead, with a black window to close.

## 4. Clips to look at

The [public subset](https://huggingface.co/datasets/Voxel51/Egocentric_10K_subset) contains about 50 clips for each of 8 workers in factory 51. This step takes clip 10 of a worker. The setup script already got the face detector. Choose worker numbers 1 through 8. Each is about 90 MB before blurring. The helper checks the source against its pinned hash and processes it in memory. Only the silent, automatically blurred output and its contact sheet are saved.

```powershell
.venv\Scripts\activate
python scripts/scout_public.py 1
stepclock scan data-scout/raw/factory051_worker001_00010.blurred.mp4 --data data-scout
```

Inspect the image in `data-scout` and review the video locally for missed faces. Scouting outputs are separate from registered studies. Keep them private and remove them when the study ends. Motion matches have arbitrary starting phases and may include non-work motion. A proposed period with zero matches does not confirm a repeated job.

A good first job takes 10 to 60 seconds, has 4 to 7 steps of 1.5 seconds or more, and every step ends with something you can see.

The full data set, Egocentric-10K, asks you to log in and accept its conditions. Only you can do that.

## Phase 0 is done when

- `stepclock features` turns a 3-minute clip into about 1,350 rows of 1,024 numbers.
- You wrote down the seconds for each clip and the peak memory for ViT-B and ViT-L.
- You have three candidate jobs with a score for each.

## If something fails

- **"running scripts is disabled":** start the script with the full line from step 2.
- **Weights refuse to load:** delete `weights\vitl.small.pt` and `weights\vitl.pt`, then run step 3 again.
- **A long run at night:** plug the laptop in and set Windows to never sleep. Finished parts are kept, so after a stop you run `stepclock features` again.
