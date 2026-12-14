# OTDR SOR Creator

A small Windows desktop utility that creates **synthetic** OTDR `.SOR` traces from manually entered cable and event parameters. It does not measure fiber and its output is not evidence of a real field test.

## Run from Python

Install Python 3.10 or later, then run:

```text
py app.py
```

The interface uses Python's built-in Tkinter library.
It also shows a live preview of the simulated trace before saving the SOR file.

## Build a Windows executable

On Windows, run `build_windows.bat`. The executable will be written to `dist\OTDR-SOR-Creator.exe`.

## Event input

Enter one event per line:

```text
position_m,loss_dB[,reflectance_dB,comment]
```

Example:

```text
1200,0.15,-45,Splice
2500,0.30,,Non-reflective event
```

The start and end-of-fiber events are added automatically. The generated SOR format is based on publicly available reverse-engineered descriptions; vendor applications may differ in which SOR variants they accept.
