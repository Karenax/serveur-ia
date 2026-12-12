param([string]$Source, [string]$Destination, [string]$Inventory, [string]$RootTemplate)
$ErrorActionPreference = 'Stop'
$access = [Security.AccessControl.AccessControlSections]::Access
$sections = $access -bor [Security.AccessControl.AccessControlSections]::Owner
$sid = [Security.Principal.SecurityIdentifier]
$inherited = [int][Security.AccessControl.AceFlags]::Inherited

function Read-Security([string]$Path, [bool]$Directory) {
    if ([IO.File]::GetAttributes($Path) -band [IO.FileAttributes]::ReparsePoint) {
        throw "Redirection imprévue pour les permissions : $Path"
    }
    if ($Directory) { return [IO.Directory]::GetAccessControl($Path, $sections) }
    return [IO.File]::GetAccessControl($Path, $sections)
}

function Read-Dacl($Security) {
    $descriptor = [Security.AccessControl.RawSecurityDescriptor]::new(
        $Security.GetSecurityDescriptorBinaryForm(), 0)
    if ($null -eq $descriptor.DiscretionaryAcl) { throw 'DACL absente de la source.' }
    return ,$descriptor.DiscretionaryAcl
}

function Rule-Signature($Dacl, [bool]$All) {
    $values = foreach ($rule in $Dacl) {
        if ($All -or -not ([int]$rule.AceFlags -band $inherited)) {
            $bytes = [byte[]]::new($rule.BinaryLength)
            $rule.GetBinaryForm($bytes, 0)
            [Convert]::ToBase64String($bytes)
        }
    }
    return ($values -join ',')
}

$paths = [IO.File]::ReadAllText($Inventory) | ConvertFrom-Json
foreach ($name in $paths) {
    try {
    $from = [IO.Path]::Combine($Source, $name)
    $to = [IO.Path]::Combine($Destination, $name)
    $directory = [IO.Directory]::Exists($from)
    $original = Read-Security $from $directory
    $target = Read-Security $to $directory
    $oldAcl = Read-Dacl $original
    $protected = $original.AreAccessRulesProtected
    $expected = Rule-Signature $oldAcl $protected
    if ($name -eq '.' -and !$protected) {
        # Keep the new root private, including inherited denials from above the old root.
        $template = Read-Security $RootTemplate $true
        $target.SetSecurityDescriptorSddlForm($template.GetSecurityDescriptorSddlForm($access), $access)
        foreach ($rule in $original.GetAccessRules($true, $true, $sid)) {
            if ($rule.AccessControlType -eq 'Deny') { $target.AddAccessRule($rule) }
        }
    } elseif ($protected) {
        $target.SetSecurityDescriptorSddlForm($original.GetSecurityDescriptorSddlForm($access), $access)
    } else {
        # Let the operating system inherit from the new parent. Preserve the bytes of
        # every explicit ACE, including its scope, mask, owner rights and conditions.
        $explicit = [Security.AccessControl.RawAcl]::new($oldAcl.Revision, $oldAcl.Count)
        foreach ($entry in $oldAcl) {
            if (-not ([int]$entry.AceFlags -band $inherited)) { $explicit.InsertAce($explicit.Count, $entry) }
        }
        $flags = [Security.AccessControl.ControlFlags]::DiscretionaryAclPresent
        $descriptor = [Security.AccessControl.RawSecurityDescriptor]::new($flags, $null, $null, $null, $explicit)
        $target.SetSecurityDescriptorSddlForm($descriptor.GetSddlForm($access), $access)
        $target.SetAccessRuleProtection($false, $false)
    }
    $owner = $original.GetOwner($sid)
    if ($owner -ne $target.GetOwner($sid)) { throw "Le propriétaire source a changé, SID $owner." }
    if ($directory) { [IO.Directory]::SetAccessControl($to, $target) }
    else { [IO.File]::SetAccessControl($to, $target) }
    $applied = Read-Security $to $directory
    if ($applied.GetOwner($sid) -ne $owner) { throw "Propriétaire différent après copie : $name" }
    if ($name -ne '.' -or $protected) {
        if ($applied.AreAccessRulesProtected -ne $protected -or
            (Rule-Signature (Read-Dacl $applied) $protected) -cne $expected) {
            throw "DACL différente après copie : $name"
        }
    }
    } catch { throw "Permissions NTFS, chemin relatif [$name] : $($_.Exception.GetBaseException().Message)" }
}

# Verify every object again after inheritance from the final root has propagated.
foreach ($name in $paths) {
    try {
        $from = [IO.Path]::Combine($Source, $name)
        $to = [IO.Path]::Combine($Destination, $name)
        $dir = [IO.Directory]::Exists($from)
        $src = Read-Security $from $dir
        $dst = Read-Security $to $dir
        if ($src.GetOwner($sid) -ne $dst.GetOwner($sid)) { throw 'Propriétaire différent.' }
        if ($name -eq '.' -and !$src.AreAccessRulesProtected) {
            if (!$dst.AreAccessRulesProtected) { throw 'Racine de destination non protégée.' }
        } elseif ($src.AreAccessRulesProtected -ne $dst.AreAccessRulesProtected -or
                (Rule-Signature (Read-Dacl $src) $src.AreAccessRulesProtected) -cne
                (Rule-Signature (Read-Dacl $dst) $src.AreAccessRulesProtected)) {
            throw "DACL différente après application de l'héritage."
        }
    } catch { throw "Vérification NTFS, chemin relatif [$name] : $($_.Exception.GetBaseException().Message)" }
}
