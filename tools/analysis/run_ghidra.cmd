@echo off
rem Rebuild the Ghidra project for 0.BIN and export the decompilation of every function.
rem analyzeHeadless.bat fails on paths with spaces, so the 8.3 short path is used.
setlocal
if "%GHIDRA_HOME%"=="" set GHIDRA_HOME=C:\Tools\ghidra_12.2_PUBLIC
for %%I in ("%~dp0..\..") do set ROOT=%%~sfI
set GHIDRA_HEADLESS_MAXMEM=1200M
echo ROOT=%ROOT%
call "%GHIDRA_HOME%\support\analyzeHeadless.bat" %ROOT%\analysis\ghidra\project SteepSlope -overwrite -import %ROOT%\input\work\files\0.BIN -processor SuperH:BE:32:SH-2 -loader BinaryLoader -loader-baseAddr 0x06004000 -scriptPath %ROOT%\analysis\ghidra\scripts -preScript SeedFunctions.java %ROOT%\analysis\functions\seeds.txt -postScript ExportAll.java %ROOT%\analysis\ghidra\decompiled
