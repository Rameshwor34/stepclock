# Filming so that the times are right

Every time in a study rests on the clock of the camera and on what can be seen. This page takes ten minutes to read and saves a study that has to be filmed again. The law and the people come first: [Before you film people at work](WORKERS.md).

## The camera

- **Place.** On a stand, sideways, both hands and the whole workplace in the picture. No window behind the work.
- **Size.** 1080p. A picture below 480 lines is hardly enough to see fingers, and the program asks before it takes one.
- **Rate.** 30 pictures a second, or 25. At 10 pictures a second, an edge can only be found to a tenth of a second. The sheet names the rate of each video.
- **Normal speed.** No slow motion and no time lapse. If a phone wrote down how fast it really filmed, Stepclock sees it and corrects the clock. Not every phone does, so look at the video once: does the work run at its usual pace?
- **HDR off.** On an iPhone: Settings, Camera, Record Video, HDR Video. Stepclock turns HDR into normal colours, but the picture is better without the detour.
- **One recording.** Cameras that cut long recordings into files lose nothing: tick the files under **Add a video** and join them, or use `stepclock join`.

## Is the clock of the camera right? A check of ten minutes

Most phones are exact. Old recorders and cheap network cameras can be one percent off, and then every time in the study is too. Check each camera once, and again after a repair.

1. Start a stopwatch on a second phone. Use one that shows hundredths.
2. Film its display for ten minutes without a break.
3. Open the video, for example in the player of Stepclock. Note what the stopwatch shows near the beginning, and the second of the video at that moment. Do the same near the end.
4. Real seconds, divided by seconds of the video, is the clock. An example: the stopwatch went on by 594.0 s while the video went on by 600.0 s. The clock is 594 / 600 = 0.99.
5. Between 0.999 and 1.001 there is nothing to do. Otherwise enter the number when you bring the video in, under **Only a part of it, slow motion, or the clock of the camera**, with the day of the check. The command line has `--clock 0.99 --clock-day 2026-12-31`.

The copy that Stepclock makes then runs on the real time. The number and the day stand in the method part of the sheet. A video that is in the study already keeps its clock, because its labels would move. Bring it in again.

## Only what is needed

- **A part of the time.** Twenty useful minutes of a shift are enough. Everything you leave out needs no blur, no features and no place, and it shows nobody.
- **A part of the picture.** Pull a rectangle around the workplace. A second worker or a moving machine behind it then never gets into the study.
- **Two cameras** help where a hand is hidden. Bring both in, choose the second one under **This video**, stop both at the same event, and press **Both show the same moment**. The times come from the first one.

## A webcam or a camera in the network

**Record with a camera at this computer** uses the camera of the browser, without sound. For a fixed camera with a stream address:

```
stepclock record rtsp://user:password@192.0.2.7/stream1 --minutes 20 --name line_3
```

Put your own address there. The password is written nowhere by Stepclock, but it stays in the history of your command window. Such a camera also films people who only pass by, so tell them, and stop the recording when the study has enough.

## Kinds of files

Stepclock takes .mp4, .mov, .m4v, .mkv, .avi, .webm, .mts, .m2ts, .ts, .3gp, .wmv, .asf, .mpg, .vob, .flv, .ogv, .mxf and .dav. Old cameras store two half pictures at a time, and these are put together. If a file is refused, the message of ffmpeg stands beside it.
