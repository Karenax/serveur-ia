param([ValidatePattern('^[0-9]{5}$')][string]$Code = (Get-Random -Minimum 10000 -Maximum 100000))
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Windows.Forms
$form = [Windows.Forms.Form]::new()
$form.Text = 'Kiara — fenêtre de recette'
$form.Width = 560
$form.Height = 200
$label = [Windows.Forms.Label]::new()
$label.Text = 'Note de recette'
$label.SetBounds(18, 18, 250, 25)
$note = [Windows.Forms.TextBox]::new()
$note.Name = 'KiaraNote'
$note.AccessibleName = 'Note de recette'
$note.Text = 'État initial'
$note.SetBounds(18, 50, 490, 35)
$visual = [Windows.Forms.Label]::new()
$visual.Font = [Drawing.Font]::new('Segoe UI', 18)
$visual.Text = "Code visuel   $Code"
$visual.SetBounds(18, 83, 480, 48)
$form.Controls.AddRange(@($label, $note, $visual))
$form.Add_Shown({ [Console]::WriteLine($form.Handle.ToInt64()); [Console]::Out.Flush() })
try { [void]$form.ShowDialog() } finally { $form.Dispose() }
