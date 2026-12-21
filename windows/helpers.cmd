@echo off
setlocal
rem Run in an isolated build output with the x64 MSVC environment active.
if not defined VSCMD_ARG_TGT_ARCH exit /b 10
if /I not "%VSCMD_ARG_TGT_ARCH%"=="x64" exit /b 11
set "ARGS=/nologo /std:c11 /O2 /MT /utf-8 /D_CRT_SECURE_NO_WARNINGS"
cl.exe %ARGS% /LD audio\voice.c /link /OUT:tools\palvoice.dll /EXPORT:bl_voice_open /EXPORT:bl_voice_close /EXPORT:bl_voice_mix /EXPORT:bl_voice_rate /EXPORT:bl_voice_samples || exit /b 12
cl.exe %ARGS% /LD audio\bgm.c /link /OUT:tools\palbgm.dll /EXPORT:bl_bgm_open /EXPORT:bl_bgm_close /EXPORT:bl_bgm_read || exit /b 13
cl.exe %ARGS% /LD audio\bgm.c audio\voice.c /link /OUT:tools\sound.dll /EXPORT:bl_voice_open /EXPORT:bl_voice_close /EXPORT:bl_voice_mix /EXPORT:bl_bgm_open /EXPORT:bl_bgm_close /EXPORT:bl_bgm_read || exit /b 14
cl.exe %ARGS% movie\aix_pcm.c audio\bgm.c /Fe:movie\aix_pcm.exe || exit /b 15
cl.exe %ARGS% /LD tools\trial_pack.c /Fe:tools\trial_pack.dll || exit /b 16
cl.exe %ARGS% /LD tools\stage_encoder.c /Fe:tools\stage_encoder.dll || exit /b 17
exit /b 0
