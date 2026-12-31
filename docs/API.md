# Talking to Stepclock from another program

The page speaks to the program over plain HTTP on this computer. You can do the same. This page describes the ten addresses that stay as they are within one main version. All others, listed in [ARCHITECTURE.md](ARCHITECTURE.md), may change with any version.

If you only need the times, `stepclock sheet your_job --out times.json` is simpler. [FILES.md](FILES.md) describes that file.

## Get in

`stepclock app` listens on `http://127.0.0.1:8321` and nowhere else. Each start makes a new key and writes it into `open-8321.key` in the data folder. Send it with every request:

```
curl -H "X-Key: THE_KEY" http://127.0.0.1:8321/jobs
```

Without the key the answer is `403`. A request that a web page of another address sends is refused too.

## Ten addresses that stay

| Address | Gives |
|---|---|
| `GET /about` | `{"program": "Stepclock", "version": ...}`, also without the key |
| `GET /study` | version, folder and video model of the open study |
| `GET /videos` | the videos, each with `id`, `path`, `seconds` and `state`: `ready`, `waiting`, `working`, `copying` or `failed` |
| `GET /jobs` | the step sheets, each with `job`, `version` and `steps` |
| `GET /videos/{id}/repeats?job=` | the repeats, each with `edges`: the step and its second in the video |
| `GET /jobs/{job}/times.json` | the standard times, see [FILES.md](FILES.md) |
| `GET /jobs/{job}/times.csv` | the same as a table |
| `GET /jobs/{job}/sheet.xlsx` | the Excel sheet |
| `GET /jobs/{job}/sheet.pdf` | the PDF |
| `GET /tables.zip` | every entry of the study as CSV |

## What an answer means

| Code | Means |
|---|---|
| 200 | done |
| 400, 422 | something in the request is wrong. `detail` says what, in the language of the `language` cookie |
| 403 | the key is missing or old |
| 404 | there is no such video, job or repeat |
| 409 | the program asks a question that a person has to answer. `detail` holds the question and its name |

## Please leave these to a person

Approving a time, opening the exam and accepting repeats are decisions. The program keeps the initials of whoever made them. A script that sends them with the initials of a person writes something false into the study.

## An example

```python
import json, pathlib, urllib.request

key = pathlib.Path("data/open-8321.key").read_text().strip()

def get(path):
    ask = urllib.request.Request(f"http://127.0.0.1:8321{path}", headers={"X-Key": key})
    return json.load(urllib.request.urlopen(ask))

for job in get("/jobs"):
    times = get(f"/jobs/{job['job']}/times.json")
    print(job["job"], times["standard_s"], times["approved_by"] or "draft")
```
