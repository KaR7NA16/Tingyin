Unicode true
RequestExecutionLevel user
ManifestDPIAware true

!include MUI2.nsh

!define PRODUCT_NAME "听印"
!define PRODUCT_VERSION "2026.12.05"
!define PRODUCT_EXE "Tingyin.exe"
!define REG_APP "Software\Tingyin"
!define REG_UNINSTALL "Software\Microsoft\Windows\CurrentVersion\Uninstall\Tingyin"
!define SOURCE_DIR "..\dist_candidate\Tingyin"

Name "${PRODUCT_NAME}"
OutFile "..\dist_candidate\Tingyin-Setup.exe"
InstallDir "$LOCALAPPDATA\Programs\Tingyin"
InstallDirRegKey HKCU "${REG_APP}" "InstallDir"
SetCompressor /SOLID lzma
SetCompressorDictSize 32
BrandingText "${PRODUCT_NAME} ${PRODUCT_VERSION}"

VIProductVersion "2026.12.5.0"
VIAddVersionKey "ProductName" "${PRODUCT_NAME}"
VIAddVersionKey "ProductVersion" "${PRODUCT_VERSION}"
VIAddVersionKey "FileVersion" "${PRODUCT_VERSION}"
VIAddVersionKey "FileDescription" "${PRODUCT_NAME} 安装程序"
VIAddVersionKey "LegalCopyright" ""

!define MUI_ABORTWARNING
!define MUI_FINISHPAGE_RUN "$INSTDIR\${PRODUCT_EXE}"
!define MUI_FINISHPAGE_RUN_TEXT "启动${PRODUCT_NAME}"

!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_COMPONENTS
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH

!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES

!insertmacro MUI_LANGUAGE "SimpChinese"

; 安装目录里每一项都必须真实落盘；缺任何一项就报错退出，不返回 0。
; 用条件块，不用 +N 相对跳转：相对跳转按指令条数计数，在宏里数错就会把存在的文件判成缺失。
!macro RequireFile FILE
  ${IfNot} ${FileExists} "$INSTDIR\${FILE}"
    DetailPrint "安装不完整：缺少 ${FILE}"
    SetErrorLevel 1
    Abort "安装不完整：缺少 ${FILE}"
  ${EndIf}
!macroend

Section "听印" SecMain
  SetShellVarContext current
  SetRegView 64

  ; 同目录已有旧版时，先让旧版卸载器清场，保证装完的就是本次内容。
  IfFileExists "$INSTDIR\Uninstall.exe" 0 no_previous
    ExecWait '"$INSTDIR\Uninstall.exe" /S _?=$INSTDIR' $1
  no_previous:

  SetOutPath "$INSTDIR"
  SetOverwrite on
  File /r "${SOURCE_DIR}\*.*"
  CreateDirectory "$INSTDIR\input"
  CreateDirectory "$INSTDIR\output"

  !insertmacro RequireFile "${PRODUCT_EXE}"
  !insertmacro RequireFile "runtime\audiowmark.exe"
  !insertmacro RequireFile "runtime\ffmpeg.exe"
  !insertmacro RequireFile "runtime\ffprobe.exe"
  !insertmacro RequireFile "runtime\videowmark.exe"
  !insertmacro RequireFile "COPYING"
  !insertmacro RequireFile "audiowmark-0.6.5-src.tar.gz"

  WriteUninstaller "$INSTDIR\Uninstall.exe"
  WriteRegStr HKCU "${REG_APP}" "InstallDir" "$INSTDIR"
  WriteRegStr HKCU "${REG_UNINSTALL}" "DisplayName" "${PRODUCT_NAME}"
  WriteRegStr HKCU "${REG_UNINSTALL}" "DisplayVersion" "${PRODUCT_VERSION}"
  WriteRegStr HKCU "${REG_UNINSTALL}" "Publisher" "${PRODUCT_NAME}"
  WriteRegStr HKCU "${REG_UNINSTALL}" "InstallLocation" "$INSTDIR"
  WriteRegStr HKCU "${REG_UNINSTALL}" "DisplayIcon" "$INSTDIR\${PRODUCT_EXE}"
  WriteRegStr HKCU "${REG_UNINSTALL}" "UninstallString" '"$INSTDIR\Uninstall.exe"'
  WriteRegDWORD HKCU "${REG_UNINSTALL}" "NoModify" 1
  WriteRegDWORD HKCU "${REG_UNINSTALL}" "NoRepair" 1
  SetErrorLevel 0

  IfSilent shortcuts_done
  CreateDirectory "$SMPROGRAMS\听印"
  CreateShortCut "$SMPROGRAMS\听印\听印.lnk" "$INSTDIR\${PRODUCT_EXE}" "" "$INSTDIR\${PRODUCT_EXE}" 0 SW_SHOWNORMAL
  CreateShortCut "$SMPROGRAMS\听印\卸载听印.lnk" "$INSTDIR\Uninstall.exe"
shortcuts_done:
SectionEnd

Section /o "桌面快捷方式" SecDesktop
  SetShellVarContext current
  CreateShortCut "$DESKTOP\听印.lnk" "$INSTDIR\${PRODUCT_EXE}" "" "$INSTDIR\${PRODUCT_EXE}" 0 SW_SHOWNORMAL
SectionEnd

Section "Uninstall"
  SetShellVarContext current
  SetRegView 64
  Delete "$SMPROGRAMS\听印\听印.lnk"
  Delete "$SMPROGRAMS\听印\卸载听印.lnk"
  RMDir "$SMPROGRAMS\听印"
  Delete "$DESKTOP\听印.lnk"

  Delete "$INSTDIR\${PRODUCT_EXE}"
  RMDir /r "$INSTDIR\_internal"
  RMDir /r "$INSTDIR\runtime"
  Delete "$INSTDIR\COPYING"
  Delete "$INSTDIR\audiowmark-0.6.5-src.tar.gz"
  Delete "$INSTDIR\Uninstall.exe"

  DeleteRegKey HKCU "${REG_UNINSTALL}"
  DeleteRegKey HKCU "${REG_APP}"
  ; input\ 和 output\ 里是用户音频，非空就保留。
  RMDir "$INSTDIR\input"
  RMDir "$INSTDIR\output"
  RMDir "$INSTDIR"
SectionEnd
