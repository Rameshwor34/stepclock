# Set up on a Windows laptop

Two ways lead to the program. The **installer** is for people who use it: see [In a firm](#in-a-firm) for proxies, computers without internet and silent installation. The **script** below is for people who work on the code. For [Mac and Linux](#mac-and-linux), see the end.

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

## In a firm

**What the installer does.** It needs no administrator. The program goes to `%LOCALAPPDATA%\Programs\Stepclock`, and the private Python, the packages and the studies into a folder that you choose. That folder has to be new or empty, because Stepclock deletes its own packages in it later. The first start gets about 3 GB with a graphics card and about 1 GB without. No PowerShell runs, only `start.cmd`, `uv.exe` and Python.

**Check the file first.** Each release comes with `SHA256SUMS.txt`. `Get-FileHash Stepclock-0.2.0-setup.exe` has to print the same number. `THIRD_PARTY.txt` and `stepclock.cdx.json` list what is inside.

**A proxy.** The first start takes the proxy of Windows, and `HTTPS_PROXY` if you set one. It trusts the certificates that Windows trusts, so a network that looks into its traffic works once your own certificate is in Windows. These addresses have to be reachable:

| Address | For |
|---|---|
| `github.com`, `release-assets.githubusercontent.com`, `releases.astral.sh` | the private Python, and the code of the video model |
| `pypi.org`, `files.pythonhosted.org` | the packages, each with a checksum |
| `download.pytorch.org` | PyTorch |
| `dl.fbaipublicfiles.com` or `huggingface.co` | the trained video model, if you order it |

**Without internet.** The files `Stepclock-0.2.0-offline-setup*` bring Python and every package along. Keep all parts in one folder and start the `.exe`. Put a zip of ffmpeg for Windows, for example `ffmpeg-release-essentials.zip` from gyan.dev, next to it, and it is set up too. The trained video model is a file as well: put `vitl.small.pt` from a computer that has it into the folder `weights` of the studies.

**On many computers.** Run this for each user, because everything belongs to the user:

```
Stepclock-0.2.0-setup.exe /VERYSILENT /SUPPRESSMSGBOXES /NORESTART /HOME="D:\Stepclock" /PREPARE
```

| Option | Does |
|---|---|
| `/HOME="D:\Stepclock"` | the folder for the packages and the studies |
| `/PREPARE` | gets everything ready now, and not at the first start. Nothing is asked. ffmpeg has to be there already or lie beside the installer |
| `/TASKS=desktop` | an icon on the desktop |
| `/LOG="install.log"` | writes down what happened |

`unins000.exe /VERYSILENT` in the folder of the program removes it and keeps the studies. With `/DELETESTUDIES` the videos, labels and times go too. When a person uninstalls it, Windows asks about them, and No is the usual answer.

**ARM.** The installer also starts on Windows laptops with an ARM chip, through the emulation of Windows. A weekly check on GitHub tries that. Nobody has used it for real work yet, and there is no graphics card for the video model.

Nobody has tried the installer in a real firm network yet. If something stops it, please [tell us](https://github.com/Rameshwor34/stepclock/issues) what the black window said.

## Mac and Linux

There is no installer. With [uv](https://docs.astral.sh/uv) one command sets up a private copy:

```
uv tool install --python 3.13 git+https://github.com/Rameshwor34/stepclock
stepclock demo
```

ffmpeg comes from `brew install ffmpeg` or `sudo apt install ffmpeg`. Everything runs in the browser there: `stepclock app --open`. Mac needs version 15 or newer. GitHub runs the tests on a Mac with an Apple chip. Nobody has timed a real job on one yet.
