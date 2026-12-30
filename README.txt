VIDEO SPLITTER - STANDALONE WINDOWS EXE BUILD
=============================================

IMPORTANT
---------
This folder contains the source and an automated Windows build workflow.
The current ChatGPT file-building environment is Linux, so it cannot produce
or test a native Windows .exe directly. The GitHub Actions workflow below
builds the Windows executable on a real Windows runner.

WHAT THE FINAL EXE CONTAINS
---------------------------
- The Video Splitter desktop interface.
- FFmpeg and FFprobe bundled inside the one-file executable.
- The target Windows computer does NOT need Python or a separate FFmpeg install.

HOW TO GET THE EXE (GitHub Actions)
-----------------------------------
1. Sign in to GitHub and create a new empty repository.
2. Upload all files from this folder, including the hidden
   .github/workflows/build-windows.yml file, to the repository.
3. Open the repository's Actions tab.
4. Select "Build Windows Video Splitter EXE".
5. Click "Run workflow" (if it has not started automatically).
6. Wait for the workflow to finish successfully.
7. Open the completed workflow run. Under Artifacts, download
   "VideoSplitter-Windows".
8. Extract the downloaded artifact. It contains VideoSplitter.exe.
9. Copy VideoSplitter.exe to your Windows computer and double-click it.

The build machine uses Python only to package the app. The finished EXE
does not require Python on the computer where you run it.

FILES
-----
Video_Splitter.py            Application source
.github/workflows/...        Automated Windows build instructions
README.txt                   This guide

FEATURES
--------
- Browse for a video file.
- Split by clip duration in minutes, or by number of equal parts.
- Choose fast stream-copy splitting or more accurate re-encoding.
- Creates a separate [VideoName]_clips folder beside the source video.
- Opens the output folder when processing finishes.

LIMITATION
----------
Fast stream-copy splitting cuts at nearby keyframes, so boundaries can vary
slightly from the exact requested duration. Accurate mode re-encodes and is
slower, but gives more precise segment boundaries.
