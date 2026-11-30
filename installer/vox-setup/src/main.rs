//! Project Vox Windows installer.
//!
//! A self-contained Rust installer that:
//!   * Copies Project Vox files to the target install directory
//!   * Creates desktop + Start Menu shortcuts (via PowerShell)
//!   * Registers the app in Add/Remove Programs (HKCU Uninstall key)
//!   * Provides an uninstall mode

use std::env;
use std::fs;
use std::path::{Path, PathBuf};
use std::process::Command;

const APP_NAME: &str = "Project Vox";
const UNINSTALL_KEY: &str =
    "HKCU:\\Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\ProjectVox";

fn main() {
    let args: Vec<String> = env::args().collect();

    if args.contains(&"--help".to_string()) || args.contains(&"-h".to_string()) {
        print_help();
        return;
    }

    if args.contains(&"--uninstall".to_string()) {
        uninstall();
        return;
    }

    let install_dir = args
        .iter()
        .position(|a| a == "--install-dir")
        .and_then(|i| args.get(i + 1))
        .map(PathBuf::from)
        .unwrap_or_else(default_install_dir);

    let source_dir = args
        .iter()
        .position(|a| a == "--source-dir")
        .and_then(|i| args.get(i + 1))
        .map(PathBuf::from)
        .unwrap_or_else(|| {
            // Default: look for the Project Vox source tree next to this exe
            exe_dir().join("../../..").canonicalize().unwrap_or_default()
        });

    install(&install_dir, &source_dir);
}

fn print_help() {
    println!("vox-setup — Project Vox Windows Installer");
    println!();
    println!("Usage:");
    println!("  vox-setup.exe [--install-dir <path>] [--source-dir <path>]");
    println!("  vox-setup.exe --uninstall");
    println!("  vox-setup.exe --help");
    println!();
    println!("Options:");
    println!("  --install-dir <path>  Target installation directory");
    println!("                        (default: %LOCALAPPDATA%\\Project Vox)");
    println!("  --source-dir <path>   Source directory to copy files from");
    println!("                        (default: project tree next to this exe)");
    println!("  --uninstall           Remove Project Vox and its shortcuts");
    println!("  --help                Show this help");
}

fn default_install_dir() -> PathBuf {
    dirs_next().join(APP_NAME)
}

/// Returns %LOCALAPPDATA% or falls back to %USERPROFILE%\\AppData\\Local.
fn dirs_next() -> PathBuf {
    if let Ok(v) = env::var("LOCALAPPDATA") {
        return PathBuf::from(v);
    }
    if let Ok(v) = env::var("USERPROFILE") {
        return PathBuf::from(v).join("AppData").join("Local");
    }
    PathBuf::from("C:\\")
}

fn exe_dir() -> PathBuf {
    env::current_exe().ok().and_then(|p| p.parent().map(|p| p.to_path_buf())).unwrap_or_default()
}

fn install(install_dir: &Path, source_dir: &Path) {
    println!("=== Project Vox Installer ===");
    println!("Source: {}", source_dir.display());
    println!("Target: {}", install_dir.display());
    println!();

    // -- Create target directory -------------------------------------------
    if let Err(e) = fs::create_dir_all(install_dir) {
        eprintln!("Failed to create install directory: {e}");
        std::process::exit(1);
    }

    // -- Copy files --------------------------------------------------------
    // Copy everything except build artifacts, .git, and target dirs.
    let skip_names = [
        ".git", "target", "node_modules", "__pycache__", ".pytest_cache",
        "venv", ".venv",
    ];
    let skip_exts = [".pyc", ".pyo", ".pdb", ".dll.a", ".lib", ".exe", ".dll"];

    let mut copied = 0u64;
    copy_recursive(source_dir, install_dir, &skip_names, &skip_exts, &mut copied);
    println!("Copied {copied} files.");

    // -- Copy the Rust debug logger DLL into the install dir ---------------
    let dll_src = source_dir.join("native").join("vox_debug_logger.dll");
    if dll_src.exists() {
        let dll_dst = install_dir.join("native").join("vox_debug_logger.dll");
        if let Some(parent) = dll_dst.parent() {
            let _ = fs::create_dir_all(parent);
        }
        if let Err(e) = fs::copy(&dll_src, &dll_dst) {
            eprintln!("Warning: failed to copy debug logger DLL: {e}");
        } else {
            println!("Installed native/vox_debug_logger.dll");
        }
    }

    // -- Create launcher batch file ----------------------------------------
    let launcher = install_dir.join("vox.bat");
    let launcher_content = format!(
        "@echo off\r\nsetlocal\r\nset PYTHON={}\r\nset VOX_HOME={}\r\ncd /d \"%VOX_HOME%\\src\"\r\n\"%PYTHON%\" -m vox %*\r\n",
        "C:\\\\Program Files\\\\Python312\\\\python.exe",
        install_dir.display()
    );
    if let Err(e) = fs::write(&launcher, launcher_content) {
        eprintln!("Failed to write launcher: {e}");
        std::process::exit(1);
    }
    println!("Created launcher: vox.bat");

    // -- Create shortcuts ---------------------------------------------------
    create_shortcuts(install_dir);

    // -- Register in Add/Remove Programs -----------------------------------
    register_uninstall(install_dir);

    println!();
    println!("=== Installation complete ===");
    println!("Run: {} ", install_dir.join("vox.bat").display());
}

fn copy_recursive(
    src: &Path,
    dst: &Path,
    skip_names: &[&str],
    skip_exts: &[&str],
    copied: &mut u64,
) {
    if !src.is_dir() {
        return;
    }
    let entries = match fs::read_dir(src) {
        Ok(e) => e,
        Err(_) => return,
    };
    for entry in entries {
        let entry = match entry {
            Ok(e) => e,
            Err(_) => continue,
        };
        let path = entry.path();
        let name = match entry.file_name().to_str() {
            Some(n) => n.to_string(),
            None => continue,
        };

        if skip_names.iter().any(|s| *s == name) {
            continue;
        }
        if skip_exts.iter().any(|ext| name.ends_with(ext)) {
            continue;
        }

        let rel = path.strip_prefix(src).unwrap_or(&path);
        let dest = dst.join(rel);

        if path.is_dir() {
            let _ = fs::create_dir_all(&dest);
            copy_recursive(&path, &dest, skip_names, skip_exts, copied);
        } else {
            if let Some(parent) = dest.parent() {
                let _ = fs::create_dir_all(parent);
            }
            if fs::copy(&path, &dest).is_ok() {
                *copied += 1;
            }
        }
    }
}

fn create_shortcuts(install_dir: &Path) {
    let vox_bat = install_dir.join("vox.bat");
    let vox_bat_str = vox_bat.to_string_lossy();

    // Desktop shortcut
    if let Ok(desktop) = std::env::var("USERPROFILE") {
        let desktop = Path::new(&desktop).join("Desktop").join(format!("{APP_NAME}.lnk"));
        let ps = format!(
            "$s = New-Object -COM WScript.Shell; $s.CreateShortcut('{desktop}').TargetPath = '{vox_bat}'; $s.CreateShortcut('{desktop}').Save()",
            desktop = desktop.display().to_string().replace("'", "''"),
            vox_bat = vox_bat_str.replace("'", "''")
        );
        if run_powershell(&ps) {
            println!("Created desktop shortcut");
        } else {
            eprintln!("Warning: failed to create desktop shortcut");
        }
    }

    // Start Menu shortcut
    if let Ok(programs) = std::env::var("APPDATA") {
        let start_menu = Path::new(&programs)
            .join("Microsoft")
            .join("Windows")
            .join("Start Menu")
            .join("Programs")
            .join(APP_NAME)
            .join(format!("{APP_NAME}.lnk"));
        if let Some(parent) = start_menu.parent() {
            let _ = fs::create_dir_all(parent);
        }
        let ps = format!(
            "$s = New-Object -COM WScript.Shell; $s.CreateShortcut('{start_menu}').TargetPath = '{vox_bat}'; $s.CreateShortcut('{start_menu}').Save()",
            start_menu = start_menu.display().to_string().replace("'", "''"),
            vox_bat = vox_bat_str.replace("'", "''")
        );
        if run_powershell(&ps) {
            println!("Created Start Menu shortcut");
        } else {
            eprintln!("Warning: failed to create Start Menu shortcut");
        }
    }
}

fn run_powershell(ps: &str) -> bool {
    let output = Command::new("powershell.exe")
        .args(["-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", &ps])
        .output();
    match output {
        Ok(o) => o.status.success(),
        Err(_) => false,
    }
}

fn register_uninstall(install_dir: &Path) {
    let display_name = APP_NAME;
    let install_location = install_dir.to_string_lossy();
    let uninstall_string = format!("{} --uninstall", install_dir.join("vox-setup.exe").display());

    let commands = vec![
        format!(
            "Set-ItemProperty -Path '{}' -Name 'DisplayName' -Value '{}' -Force",
            UNINSTALL_KEY, display_name
        ),
        format!(
            "Set-ItemProperty -Path '{}' -Name 'InstallLocation' -Value '{}' -Force",
            UNINSTALL_KEY, install_location
        ),
        format!(
            "Set-ItemProperty -Path '{}' -Name 'UninstallString' -Value '{}' -Force",
            UNINSTALL_KEY, uninstall_string
        ),
        format!(
            "Set-ItemProperty -Path '{}' -Name 'Publisher' -Value 'Arega' -Force",
            UNINSTALL_KEY
        ),
        format!(
            "Set-ItemProperty -Path '{}' -Name 'Version' -Value '0.1.0' -Force",
            UNINSTALL_KEY
        ),
        format!(
            "Set-ItemProperty -Path '{}' -Name 'NoModify' -Value 1 -Force",
            UNINSTALL_KEY
        ),
        format!(
            "Set-ItemProperty -Path '{}' -Name 'NoRepair' -Value 1 -Force",
            UNINSTALL_KEY
        ),
    ];

    // Create the key first, then set properties.
    let create_key = format!("New-Item -Path '{}' -Force | Out-Null", UNINSTALL_KEY);
    if !run_powershell(&create_key) {
        eprintln!("Warning: failed to create uninstall registry key");
        return;
    }

    for cmd in &commands {
        if !run_powershell(cmd) {
            eprintln!("Warning: failed to set uninstall property: {cmd}");
        }
    }
    println!("Registered in Add/Remove Programs");
}

fn uninstall() {
    println!("=== Project Vox Uninstaller ===");

    // Read install location from registry before removing.
    let install_location = read_registry_string(
        "HKCU:\\Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\ProjectVox",
        "InstallLocation",
    );

    // Validate install directory is under LOCALAPPDATA to prevent
    // deletion of arbitrary paths if the registry has been tampered with.
    let allowed_base = dirs_next();
    let allowed = install_location
        .as_ref()
        .map(|loc| Path::new(loc).is_absolute() && dirs_next().join(APP_NAME) == Path::new(loc).parent().parent())
        .unwrap_or(false);

    // Remove shortcuts
    if let Ok(profile) = std::env::var("USERPROFILE") {
        let desktop = Path::new(&profile).join("Desktop").join(format!("{APP_NAME}.lnk"));
        if desktop.exists() {
            if fs::remove_file(&desktop).is_ok() {
                println!("Removed desktop shortcut");
            }
        }
    }
    if let Ok(appdata) = std::env::var("APPDATA") {
        let start_menu = Path::new(&appdata)
            .join("Microsoft")
            .join("Windows")
            .join("Start Menu")
            .join("Programs")
            .join(APP_NAME)
            .join(format!("{APP_NAME}.lnk"));
        if start_menu.exists() {
            if fs::remove_file(&start_menu).is_ok() {
                println!("Removed Start Menu shortcut");
            }
        }
    }

    // Remove registry key
    let ps = format!(
        "Remove-Item -Path '{}' -Recurse -Force -ErrorAction SilentlyContinue",
        UNINSTALL_KEY
    );
    if run_powershell(&ps) {
        println!("Removed Add/Remove Programs entry");
    }

    // Remove install directory — only if path is validated
    if let Some(loc) = install_location {
        let install_dir = PathBuf::from(&loc);
        if allowed && install_dir.exists() {
            if fs::remove_dir_all(&install_dir).is_ok() {
                println!("Removed install directory: {}", install_dir.display());
            } else {
                eprintln!("Warning: failed to remove install directory");
            }
        } else if !allowed {
            eprintln!("Warning: install location failed validation; not deleting to prevent arbitrary deletion.");
        }
    }

    println!("=== Uninstallation complete ===");
}

fn read_registry_string(key: &str, value: &str) -> Option<String> {
    let ps = format!(
        "try {{ (Get-ItemProperty -Path '{}' -Name '{}' -ErrorAction Stop).{} }} catch {{ }}",
        key, value, value
    );
    let output = Command::new("powershell.exe")
        .args(["-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", &ps])
        .output()
        .ok()?;
    let stdout = String::from_utf8_lossy(&output.stdout);
    let trimmed = stdout.trim();
    if trimmed.is_empty() {
        None
    } else {
        Some(trimmed.to_string())
    }
}
