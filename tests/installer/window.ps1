Add-Type @"
using System; using System.Text; using System.Runtime.InteropServices;
public class W {
 public delegate bool E(IntPtr h, IntPtr l);
 [DllImport("user32.dll")] public static extern bool EnumWindows(E e, IntPtr l);
 [DllImport("user32.dll")] public static extern bool EnumChildWindows(IntPtr p, E e, IntPtr l);
 [DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(IntPtr h, out uint p);
 [DllImport("user32.dll", CharSet=CharSet.Unicode)] public static extern int GetClassName(IntPtr h, StringBuilder s, int n);
 [DllImport("user32.dll", CharSet=CharSet.Unicode)] public static extern IntPtr SendMessage(IntPtr h, uint m, IntPtr w, StringBuilder l);
 [DllImport("user32.dll")] public static extern bool PostMessage(IntPtr h, uint m, IntPtr w, IntPtr l);
 [DllImport("user32.dll")] public static extern bool IsWindowVisible(IntPtr h);
 [DllImport("user32.dll")] public static extern bool IsWindowEnabled(IntPtr h);
 [DllImport("user32.dll")] public static extern bool PrintWindow(IntPtr h, IntPtr dc, uint f);
 [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr h, out R r);
 public struct R { public int l,t,r,b; }
 public static string Text(IntPtr h) { var s = new StringBuilder(2048); SendMessage(h, 13, (IntPtr)2048, s); return s.ToString(); }
 public static string Cls(IntPtr h) { var s = new StringBuilder(256); GetClassName(h, s, 256); return s.ToString(); }
}
"@
Add-Type -AssemblyName System.Drawing
function Get-Tops($id) { $l=New-Object System.Collections.ArrayList; [void][W]::EnumWindows({param($h,$x) $p=0; [void][W]::GetWindowThreadProcessId($h,[ref]$p); if($p -eq $id -and [W]::IsWindowVisible($h)){[void]$l.Add($h)}; $true},[IntPtr]::Zero); $l }
function Get-Kids($h) { $l=New-Object System.Collections.ArrayList; [void][W]::EnumChildWindows($h,{param($c,$x) [void]$l.Add($c); $true},[IntPtr]::Zero); $l }
function Show-Win($h) { "[" + [W]::Cls($h) + "] " + [W]::Text($h); foreach($k in Get-Kids $h){ "   " + [W]::Cls($k) + " | " + [W]::Text($k) + " | visible " + [W]::IsWindowVisible($k) + " enabled " + [W]::IsWindowEnabled($k) } }
function Save-Win($h,$f) { $r=New-Object W+R; [void][W]::GetWindowRect($h,[ref]$r); $b=New-Object System.Drawing.Bitmap(($r.r-$r.l),($r.b-$r.t)); $g=[System.Drawing.Graphics]::FromImage($b); $d=$g.GetHdc(); [void][W]::PrintWindow($h,$d,2); $g.ReleaseHdc($d); $b.Save($f); $g.Dispose() }
