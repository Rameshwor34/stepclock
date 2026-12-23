# Security

Only the newest version gets repairs.

## Report a weakness

Please do not describe it in a public issue. Open an issue that only says "security contact, please", and you will be told where to send the details.

## What the program protects, and what it does not

- It listens on `127.0.0.1` only. Other computers cannot reach it, and it refuses changes that another web page sends.
- It has no accounts. Anyone who can use your computer account can see and change the study.
- Video, labels and results are ordinary files in the data folder. They are not encrypted. Use the disk encryption of your system, such as BitLocker.
- Blurring finds most faces, not all. A person has to check the copy before it is added.
- The weights are loaded in a mode that cannot run code. The model code of Meta is fetched from GitHub at one fixed commit.
- A weekly job compares the packages with the list of known weaknesses.
