# Files for other programs

Stepclock gives its results to Excel, to people who print, and to planning and ERP programs. This page lists the names that stay the same. When a name has to change, the number in `format` goes up.

## Times as CSV and JSON

On the page, **Review → Other files**. On the command line, `stepclock sheet your_job --out times.csv` or `times.json`.

The CSV is UTF-8 with commas and a point in every number. It has one row for each step, and one row with `id` 0 for the whole repeat. All times are in seconds.

| Column | Holds |
|---|---|
| `job`, `version` | the job and the version of its steps |
| `approved_by` | who approved the times, empty for a draft |
| `id`, `name` | number and name of the step |
| `repeats` | how many normal repeats have this step |
| `mean_s`, `median_s` | seconds when the step happens |
| `per_repeat` | how often it happens in one repeat, such as 0.2 |
| `rating`, `allowance` | as shares: 1.10 and 0.12 |
| `standard_s` | mean × per repeat × rating × (1 + allowance) |
| `range_s` | the true standard time lies between `standard_s` minus and plus this. Empty when nobody knows |
| `done_by`, `value` | `hand`, `walking`, `waiting` or `machine`, and `adds value`, `needed` or `waste` |

The JSON holds the same steps under `steps`, and beside them:

| Name | Holds |
|---|---|
| `format` | `stepclock-times/1` |
| `mark` | ten letters for this very state of the study. `stepclock find` tells what they stand for |
| `approved_by`, `approved_at`, `rated_by` | who and when. Empty for a draft |
| `facts` | what the engineer wrote down, such as `operation`, `part` or `number` |
| `unit`, `pieces_per_repeat` | what is counted, and how much one repeat gives |
| `normal_repeats`, `standard_s`, `range_s` | the whole repeat |
| `added_s` | work that comes once in many pieces, for one repeat. It is not in `standard_s` |
| `minutes_per_piece`, `pieces_per_hour` | with the added work |
| `confidence` | how often such a range holds the truth, usually 0.95 |

## Your own Excel form

Under **Results → Settings** you can bring in an Excel file of your firm. Stepclock fills every cell that holds a mark in braces:

- any name of the JSON: `{job}`, `{version}`, `{approved_by}`, `{approved_at}`, `{standard_s}`, `{minutes_per_piece}`, `{pieces_per_hour}`, `{mark}`
- any fact: `{operation}`, `{part}`, `{department}`, `{number}`
- for a step, a name and its number: `{name_1}`, `{repeats_1}`, `{mean_1}`, `{rating_1}`, `{allowance_1}`, `{standard_1}`, `{range_1}`

A cell with one mark alone gets a number that Excel can calculate with. Formulas of the form stay. Lines for steps that the job does not have become empty. A mark that Stepclock does not know is named, and no file is made. On the command line: `stepclock sheet your_job --form form.xlsx --out filled.xlsx`.

## Times from a stopwatch

**Results → Compare two studies**, or `stepclock stopwatch your_job old.csv --who RP`. The CSV has a row for each repeat. The first line names the steps by number or by name, and the cells hold seconds:

```
1;2;3
3,2;10,1;4,4
3,0;9,8;4,6
```

Commas or semicolons separate the cells, and with semicolons a comma may stand in a number. These times stand beside a study from video and never mix with it.
