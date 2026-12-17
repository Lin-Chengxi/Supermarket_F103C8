@echo off
setlocal
cd /d "%~dp0"
set "PLUGINS=D:\stm32cube\STM32CubeIDE_1.16.0\STM32CubeIDE\plugins"
set "OCD=%PLUGINS%\com.st.stm32cube.ide.mcu.externaltools.openocd.win32_2.3.200.202404091248\tools\bin\openocd.exe"
set "SCRIPTS=%PLUGINS%\com.st.stm32cube.ide.mcu.debug.openocd_2.2.100.202406131243\resources\openocd\st_scripts"

"%OCD%" -s "%SCRIPTS%" -f interface/stlink-dap.cfg ^
  -c "transport select dapdirect_swd; set CHIPNAME STM32F103C8Tx; set CLOCK_FREQ 950" ^
  -c "set WORKAREASIZE 0x5000; set ENABLE_LOW_POWER 1; set STOP_WATCHDOG 1" ^
  -c "reset_config none; set CONNECT_UNDER_RESET 0; set CORE_RESET 0" ^
  -f target/stm32f1x.cfg ^
  -c "gdb_port disabled; tcl_port disabled; telnet_port disabled" ^
  -c "program Debug/Supermaret_F103C8.elf verify reset exit"
exit /b %errorlevel%
