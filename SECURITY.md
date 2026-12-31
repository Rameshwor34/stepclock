# Security

Only the newest version gets repairs.

## Report a weakness

Please do not describe it in a public issue. Open an issue that only says "security contact, please", and you will be told where to send the details.

## What the program protects, and what it does not

- It listens on `127.0.0.1` only. Other computers cannot reach it, and it refuses changes that another web page sends.
- There is one exception, off until you click **Send a video from a phone**. A second, small server then listens in your local network. It can take a video and nothing else, only with the code from your screen, and it turns itself off after 30 minutes without use.
- That line is encrypted, so others on the Wi-Fi cannot watch the video. The certificate is made on the spot and the phone cannot check it. Someone who controls the network could stand in between. On a network that you do not trust, use a cable.
- It has no accounts. Anyone who can use your computer account can see and change the study.
- Video, labels and results are ordinary files in the data folder. They are not encrypted. Use the disk encryption of your system, such as BitLocker.
- Blurring finds most faces, not all. A person has to check the copy before it is added.
- The weights are loaded in a mode that cannot run code. The model code of Meta is fetched from GitHub at one fixed commit.
- `stepclock parts` lists every package and model inside, in a format that other programs can read, with the licence of each.
- A weekly job compares the packages with the list of known weaknesses.

## What it connects to

Nothing of your study leaves the computer. The program opens a connection only when you order one of these:

| Order | Goes to |
|---|---|
| Get the video model | `dl.fbaipublicfiles.com` (Meta), or `huggingface.co` for the model `vitl2` |
| The code of the model, once | `github.com` |
| Get the face detector | `media.githubusercontent.com` (OpenCV) |
| Get public clips, with a script | `huggingface.co` |

After that it works without internet. Installing it also gets Python packages from `pypi.org` and `download.pytorch.org`.
