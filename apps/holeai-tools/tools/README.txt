Bundled native tools folder.

- Official ExifTool 13.58 is included as exiftool.exe with its required exiftool_files directory.
- HoleA.I packages this folder as an external app resource so Windows can execute it outside app.asar.
- ffmpeg-static remains the packaged FFmpeg source. Development builds may fall back to ffmpeg/exiftool on PATH when a bundled executable is unavailable.
