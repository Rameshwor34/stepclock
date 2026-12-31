# Data protection impact assessment, a form to begin with

Many firms in Europe have to write such an assessment before they film people at work (Article 35 of the GDPR). This form is filled in where the answer depends only on Stepclock. **Everything in [brackets] is yours.** It is no legal advice. Have your data protection officer or a lawyer read it, and give it to the works council if there is one.

Copy the page into your own document. Do not send a filled one to anybody outside the firm.

| | |
|---|---|
| Firm and place | [name, site] |
| Who answers for it | [name, role] |
| Data protection officer | [name, or why there is none] |
| Day, and day of the next look | [date], [date, at the latest in a year] |
| Version of Stepclock | [see the foot of the page in the program] |

## 1. What happens

**Purpose.** We film [name of the job] at [workplace] to find how long each step takes, so that we can [decision, such as set a standard time or balance the line].

**What the program does.** A person films the job. Stepclock copies the video onto one computer, blurs the faces it finds, and removes the sound, the place and the name of the camera. A person looks through the copy. The program then proposes where each step ends, a person checks it, and an engineer enters the rating and the allowance and approves the result.

**What it does not do.** It has no function to recognise faces, feelings or identity, to watch live, to compare people, or to judge one person.

| Data | Whose | Where | How long |
|---|---|---|---|
| Video with blurred faces | the people filmed, and who walks by | data folder on [computer] | until [date], entered for each video |
| Numbers made from the pictures | the same | the same | deleted with the video |
| Worker code, tool, shift, experience | the people filmed | study file on the same computer | deleted with the video |
| Times of the steps | the people filmed, by their code | the same | deleted with the video. The sheet with the mean times stays |
| Initials and days of decisions | who labels and approves | the same | [as long as the study] |
| List that links codes and people | the people filmed | **not in Stepclock.** [where] | [date] |

**Who gets it.** [Names or roles] on this computer. Nobody outside. Stepclock sends nothing: it goes to the internet only for its own parts, and only when somebody asks for them. No processor and no transfer to another country, unless you copy the folder to a service. [Say so if you do.]

## 2. Why it is allowed

- **Ground:** [legitimate interest with the weighing below, agreement with the works council, law of the country, consent]. Consent is often not valid at work, because an employee cannot freely say no. Stepclock keeps the kind of ground and its day for each video, and prints them on the sheet.
- **Are they told?** Yes, in writing on [date], with the notice in [WORKERS.md](WORKERS.md).
- **Is there a milder way?** [A stopwatch study keeps no video. Say why it is not enough here, for example because steps shorter than two seconds cannot be read off by hand.]
- **As little as possible:** [only the workplace is in the picture, only [n] minutes for each person, no sound, deleted after [n] days].

## 3. What can go wrong

Give each one a likelihood and a harm, before and after what you do about it. The third column says what is true of the program.

| Risk | For whom | What Stepclock does | What we do | Left over |
|---|---|---|---|---|
| A coworker recognises the person by clothes or hands | person filmed | blurs faces only, and says so | [few people may look, room without onlookers] | [low, middle, high] |
| The blur misses a face | anybody in the picture | asks for a look at every second of the copy and keeps who did it. It can miss faces | [who looks] | [ ] |
| Badges, screens, tattoos or papers show | person filmed, customers | does not search for them. It lists them for the person who looks | [cover them before filming, cut the picture] | [ ] |
| Times are used to judge or pay one person | person filmed | codes in place of names, a warning on sheets from one person, no comparison of people | [written promise, agreement with the council] | [ ] |
| A time from one fast person becomes a target for all | everybody at the job | says how many people were filmed and how sure the time is | [film [n] trained people, rate the pace] | [ ] |
| The laptop is lost | person filmed | the page says when the disk is not encrypted. The files themselves are not | [disk encryption, own account, locked room] | [ ] |
| The video is kept too long | person filmed | a date for each video, a list of what is due, deletion with copies and labels | [who looks at the list, how often] | [ ] |
| Somebody passes the video on | person filmed | cannot prevent it | [rule, who has access] | [ ] |
| A wrong time leads to a wrong decision | everybody at the job | a range for each time, an exam on your own job, a person approves | [stopwatch check of [n] cycles] | [ ] |

## 4. The rights of the people

| They can | How |
|---|---|
| see what is kept | `stepclock about C-001` lists everything under their number. [Who does it, within how many days] |
| have it deleted, or say no | **This video, Delete this video**, or `stepclock forget C-001`. It also goes from the copies of the study |
| have something corrected | **This video** on the page |
| ask a person about a decision | [name]. No decision is made by the program alone |

## 5. What others said

- Data protection officer: [opinion, date]
- Works council or people at the job: [opinion, date]
- If a high risk is left over, ask the authority before the first video (Article 36).

## 6. Decision

[We film from [date]. We do not film, because …]

Signed by [name, role, date]
