# For the IT department

Two pages with what you will ask before you allow a new program. [SECURITY.md](../SECURITY.md) explains the reasons, and [WINDOWS.md](WINDOWS.md#in-a-firm) has the commands for proxies, computers without internet and silent installation.

## In one look

| Question | Answer |
|---|---|
| What is it? | A program for one person on one computer. It times the steps of a job from video |
| Maker | One person, Rameshwor Poudel. The source code is public |
| Licence | PolyForm Noncommercial 1.0.0. A firm needs a paid licence |
| Systems | Windows 10 and 11 with an Intel or AMD processor, also Linux and Mac |
| Rights | A normal user account. The installer needs no administrator and no service is installed |
| Size | About 3 GB for the program, 0.6 GB for the video model after its download of 5.2 GB, and the videos |
| Graphics card | Useful, not needed |
| Accounts | None. It trusts the account of the operating system |
| Telemetry | None |
| Updates | Never by itself. A button asks GitHub for the newest version, and a person installs it |

## Network

| Direction | Address | When |
|---|---|---|
| In | `127.0.0.1:8321`, or the next free port | While the program runs. Other computers cannot reach it |
| In | One port in the local network, encrypted | Only after a click on **Send a video from a phone**. It ends after 30 minutes without use |
| Out | `dl.fbaipublicfiles.com` or `huggingface.co` | Video model, on order, once |
| Out | `zenodo.org`, `storage.googleapis.com`, `open-images-dataset.s3.amazonaws.com` | Never by the program. Only two test scripts for developers |
| Out | `github.com` | Code of the video model, once |
| Out | `media.githubusercontent.com` | Face detector, on order, once |
| Out | `api.github.com` | Look for a newer version, on order |
| Out | `pypi.org`, `files.pythonhosted.org`, `download.pytorch.org` | Installation only. The offline installer needs none of them |

After that it works without internet. A proxy is taken from the settings of the system.

## Files

| Where | What |
|---|---|
| `%LOCALAPPDATA%\Programs\Stepclock` | the program |
| The data folder, chosen by the user | videos, viewing copies, labels, results. Ordinary files, not encrypted, so use BitLocker |
| `labels\stepclock.sqlite` in there | the study: labels, ratings, approvals, and a log of decisions |
| `labels\backup` in there | copies of it, made at each start and before an update |
| `open-8321.key` in there | the key of this start. Keep the folder unreadable for other accounts |
| `%LOCALAPPDATA%\Stepclock` | the address of the last study, and the Python of the program when the installer sets it up there |

Back up the data folder like any other. Removing the program leaves it alone.

## Can we trust the file?

- `SHA256SUMS.txt` stands beside each release. GitHub signs where the file was built: `gh attestation verify Stepclock-0.2.0-setup.exe --repo Rameshwor34/stepclock`.
- The installer has no paid certificate, so Windows names an unknown publisher.
- Every package is pinned and checked against a checksum. `stepclock parts` lists them with their licences as CycloneDX.
- Each week a job compares them with the list of known weaknesses. Tests run on Linux, Windows and a Mac for each change.
- Report a weakness as [SECURITY.md](../SECURITY.md) says. You get a first answer within 7 days.

## Data protection

The program is made for video of people at work. [WORKERS.md](WORKERS.md) says what has to be settled first, and [IMPACT.md](IMPACT.md) is a form for the assessment under Article 35 of the GDPR. The maker receives no data, so there is no processor to sign a contract with.
