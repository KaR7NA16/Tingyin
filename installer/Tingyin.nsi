Unicode true
RequestExecutionLevel user
ManifestDPIAware true

!include MUI2.nsh

!define PRODUCT_NAME "听印"
!define PRODUCT_VERSION "2026.12.04"
!define PRODUCT_EXE "Tingyin.exe"
!define SOURCE_DIR "..\dist_candidate\Tingyin"

Name "${PRODUCT_NAME}"
OutFile "..\dist_candidate\Tingyin-Setup.exe"
InstallDir "$LOCALAPPDATA\Programs\Tingyin"
InstallDirRegKey HKCU "Software\Tingyin" "InstallDir"
SetCompressor /SOLID lzma
SetCompressorDictSize 32
BrandingText "${PRODUCT_NAME} ${PRODUCT_VERSION}"

VIProductVersion "2026.12.4.0"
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

Section "听印" SecMain
  SetShellVarContext current
  SetRegView 64
  SetOutPath "$INSTDIR"
  File /r "${SOURCE_DIR}\*.*"
  CreateDirectory "$INSTDIR\input"
  CreateDirectory "$INSTDIR\output"

  WriteUninstaller "$INSTDIR\Uninstall.exe"
  WriteRegStr HKCU "Software\Tingyin" "InstallDir" "$INSTDIR"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\Tingyin" "DisplayName" "${PRODUCT_NAME}"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\Tingyin" "DisplayVersion" "${PRODUCT_VERSION}"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\Tingyin" "Publisher" "${PRODUCT_NAME}"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\Tingyin" "InstallLocation" "$INSTDIR"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\Tingyin" "DisplayIcon" "$INSTDIR\${PRODUCT_EXE}"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\Tingyin" "UninstallString" '"$INSTDIR\Uninstall.exe"'
  WriteRegDWORD HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\Tingyin" "NoModify" 1
  WriteRegDWORD HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\Tingyin" "NoRepair" 1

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

  DeleteRegKey HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\Tingyin"
  DeleteRegKey HKCU "Software\Tingyin"
  RMDir "$INSTDIR\input"
  RMDir "$INSTDIR\output"
  RMDir "$INSTDIR"
SectionEnd
