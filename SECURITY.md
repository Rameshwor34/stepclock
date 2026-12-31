# Security

The newest version gets repairs. The one before it gets repairs of serious faults for six more months. `stepclock --version` and **This computer** say which one you have.

## Report a weakness

Please do not describe it in a public issue. Open the tab **Security** of the repository on GitHub and choose **Report a vulnerability**. Only you and the author can read that.

- You get a first answer within 7 days.
- Within 30 days you get a repair, or a plan with a date.
- When the repair is out, the [changelog](CHANGELOG.md) and a security advisory on GitHub say what was wrong, which versions had it, and who found it if you want to be named.

One person works on this, so these are promises to answer and not a service with a contract.

## What the program protects, and what it does not

- It listens on `127.0.0.1` only. Other computers cannot reach it, and it refuses changes that another web page sends.
- Other programs and other accounts on the same computer can reach that address too. So each start makes a new key, puts it into the address that it opens, and refuses everything without it. The key lies in the data folder as `open-8321.key`, so keep that folder where other accounts cannot read it, such as your own user folder. The generated study in the container has no key.
- No other website may show or measure your videos, and the browser is told not to store them.
- There is one exception, off until you click **Send a video from a phone**. A second, small server then listens in your local network. It can take a video and nothing else, only with the code from your screen, and it turns itself off after 30 minutes without use, also when a video broke off halfway, or after 20 wrong codes.
- That line is encrypted, so others on the Wi-Fi cannot watch the video. The certificate is made on the spot and the phone cannot check it by itself. Someone who controls the network could stand in between. To rule that out, compare the SHA-256 fingerprint beside the picture with the one in the phone's warning. On a network that you do not trust, use a cable.
- It has no accounts of its own. Anyone who can use your computer account can see and change the study. A PIN can be asked before a time is approved and before the exam opens. It is stored as a salted hash and slows guessing down, but somebody who can open the files can go around it.
- Video, labels and results are ordinary files in the data folder. They are not encrypted. Use the disk encryption of your system, such as BitLocker. On Windows, **This computer** warns when it is off.
- Every video that comes in through the page loses its sound and all notes about place, title and camera, with or without blurring.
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
| Look for a newer version | `api.github.com` |
| Get public clips, with a script | `huggingface.co` |
| Test with labels of others, with a script | `zenodo.org`, `storage.googleapis.com` and `open-images-dataset.s3.amazonaws.com` |

After that it works without internet. Installing it also gets Python packages from `pypi.org` and `download.pytorch.org`.
