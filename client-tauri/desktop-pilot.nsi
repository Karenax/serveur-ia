Unicode true
!include "MUI2.nsh"

!define PRODUCT "Kiara Bureau Pilote"
!define UNINSTALL_KEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\${PRODUCT}"
Name "${PRODUCT}"
OutFile "${PILOT_INSTALLER}"
InstallDir "$LOCALAPPDATA\${PRODUCT}"
InstallDirRegKey HKCU "${UNINSTALL_KEY}" "InstallLocation"
RequestExecutionLevel user
SetCompressor /SOLID lzma

VIProductVersion "${PILOT_VERSION}.0"
VIAddVersionKey /LANG=1036 "ProductName" "${PRODUCT}"
VIAddVersionKey /LANG=1036 "FileDescription" "Installateur de ${PRODUCT}"
VIAddVersionKey /LANG=1036 "FileVersion" "${PILOT_VERSION}"
VIAddVersionKey /LANG=1036 "LegalCopyright" "Kiara"

!define MUI_ICON "${PILOT_ICON}"
!define MUI_UNICON "${PILOT_ICON}"
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "French"

Function .onVerifyInstDir
    IfFileExists "$INSTDIR\Kiara.exe" incompatible
    IfFileExists "$INSTDIR\KiaraBureauPilote.exe" allowed
    IfFileExists "$INSTDIR\kiara-relay.exe" incompatible
    IfFileExists "$INSTDIR\kiara-agent-capture.exe" incompatible
    Goto allowed
  incompatible:
    Abort
  allowed:
FunctionEnd

Section "Installer"
    Call .onVerifyInstDir
    SetOutPath "$INSTDIR"
    SetOverwrite try
    ClearErrors
    File /oname=KiaraBureauPilote.exe "${PILOT_BINARY}"
    IfErrors failed
    File /oname=kiara-relay.exe "${PILOT_RELAY}"
    IfErrors failed
    File /oname=kiara-agent-capture.exe "${PILOT_CAPTURE}"
    IfErrors failed
    WriteUninstaller "$INSTDIR\uninstall.exe"
    IfErrors failed
    WriteRegStr HKCU "${UNINSTALL_KEY}" "DisplayName" "${PRODUCT}"
    WriteRegStr HKCU "${UNINSTALL_KEY}" "DisplayVersion" "${PILOT_VERSION}"
    WriteRegStr HKCU "${UNINSTALL_KEY}" "InstallLocation" "$INSTDIR"
    WriteRegStr HKCU "${UNINSTALL_KEY}" "DisplayIcon" "$INSTDIR\KiaraBureauPilote.exe"
    WriteRegStr HKCU "${UNINSTALL_KEY}" "UninstallString" '"$INSTDIR\uninstall.exe"'
    WriteRegDWORD HKCU "${UNINSTALL_KEY}" "NoModify" 1
    WriteRegDWORD HKCU "${UNINSTALL_KEY}" "NoRepair" 1
    CreateShortcut "$SMPROGRAMS\${PRODUCT}.lnk" "$INSTDIR\KiaraBureauPilote.exe"
    Goto done
  failed:
    MessageBox MB_OK|MB_ICONSTOP "L’installation a échoué. Fermez Kiara Bureau Pilote, puis réessayez." /SD IDOK
    SetErrorLevel 1
    Abort
  done:
SectionEnd

Section "Uninstall"
    Delete "$INSTDIR\KiaraBureauPilote.exe"
    Delete "$INSTDIR\kiara-relay.exe"
    Delete "$INSTDIR\kiara-agent-capture.exe"
    Delete "$INSTDIR\uninstall.exe"
    Delete "$SMPROGRAMS\${PRODUCT}.lnk"
    DeleteRegKey HKCU "${UNINSTALL_KEY}"
    RMDir "$INSTDIR"
SectionEnd
