//! Low-level debug logging library for Project Vox.
//!
//! Provides a C ABI so the Python application can log debug messages even
//! before Python's logging subsystem is fully initialized, and after it
//! shuts down. All logs are written to rotating files under the app data
//! directory — never audio or transcript content (privacy by design).

use std::fs::{File, OpenOptions};
use std::io::{BufWriter, Write};
use std::path::Path;
use std::sync::{Mutex, OnceLock};
use std::time::{SystemTime, UNIX_EPOCH};

/// Maximum size of a single log file before rotation (bytes).
const MAX_FILE_SIZE: u64 = 2 * 1024 * 1024; // 2 MB
/// Number of rotated backup files to keep.
const MAX_BACKUP_COUNT: u32 = 5;

/// Log level, mirrored from the caller.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum LogLevel {
    Debug,
    Info,
    Warn,
    Error,
}

impl LogLevel {
    fn from_str(s: &str) -> Self {
        match s.to_lowercase().as_str() {
            "debug" => LogLevel::Debug,
            "warn" | "warning" => LogLevel::Warn,
            "error" | "err" => LogLevel::Error,
            _ => LogLevel::Info,
        }
    }

    fn as_str(self) -> &'static str {
        match self {
            LogLevel::Debug => "DEBUG",
            LogLevel::Info => "INFO ",
            LogLevel::Warn => "WARN ",
            LogLevel::Error => "ERROR",
        }
    }

    fn order(self) -> u8 {
        match self {
            LogLevel::Debug => 0,
            LogLevel::Info => 1,
            LogLevel::Warn => 2,
            LogLevel::Error => 3,
        }
    }
}

/// Global logger state.
struct Logger {
    log_dir: Option<String>,
    level: LogLevel,
    writer: Option<BufWriter<File>>,
    current_size: u64,
}

impl Logger {
    fn new() -> Self {
        Logger {
            log_dir: None,
            level: LogLevel::Info,
            writer: None,
            current_size: 0,
        }
    }

    fn init(&mut self, log_dir: &str, level_str: &str) {
        self.log_dir = Some(log_dir.to_string());
        self.level = LogLevel::from_str(level_str);
        self.open_writer();
    }

    fn open_writer(&mut self) {
        let dir = match &self.log_dir {
            Some(d) => d,
            None => return,
        };
        let path = Path::new(dir).join("vox-debug.log");
        match OpenOptions::new()
            .create(true)
            .append(true)
            .open(&path)
        {
            Ok(f) => {
                let size = f.metadata().map(|m| m.len()).unwrap_or(0);
                self.current_size = size;
                self.writer = Some(BufWriter::new(f));
            }
            Err(e) => {
                eprintln!("[vox-debug] failed to open log file {}: {}", path.display(), e);
            }
        }
    }

    fn rotate_if_needed(&mut self) {
        if self.current_size >= MAX_FILE_SIZE {
            self.writer = None; // drop and close
            let dir = self.log_dir.as_deref().unwrap_or("");
            let path = Path::new(dir).join("vox-debug.log");

            // Rotate backups: shift vox-debug.log.N -> vox-debug.log.(N+1)
            for i in (0..MAX_BACKUP_COUNT - 1).rev() {
                let src = if i == 0 {
                    path.clone()
                } else {
                    Path::new(dir).join(format!("vox-debug.log.{}", i))
                };
                let dst = Path::new(dir).join(format!("vox-debug.log.{}", i + 1));
                if src.exists() {
                    let _ = std::fs::rename(&src, &dst);
                }
            }
            if path.exists() {
                let _ = std::fs::remove_file(&path);
            }

            self.current_size = 0;
            self.open_writer();
        }
    }

    fn write_entry(&mut self, level: LogLevel, tag: &str, message: &str) {
        // Respect minimum level.
        if level.order() < self.level.order() {
            return;
        }

        self.rotate_if_needed();

        let timestamp = format_timestamp(SystemTime::now());
        let thread_id = format!("{:?}", std::thread::current().id());

        let entry = format!(
            "[{timestamp}] {level:5} [{thread_id}] {tag}: {message}\n",
            level = level.as_str()
        );

        if let Some(w) = self.writer.as_mut() {
            if let Err(e) = w.write_all(entry.as_bytes()) {
                eprintln!("[vox-debug] write failed: {e}");
            } else {
                self.current_size += entry.len() as u64;
                if let Err(e) = w.flush() {
                    eprintln!("[vox-debug] flush failed: {e}");
                }
            }
        }

        // Also mirror to stderr so it's visible in a terminal.
        eprint!("{}", entry);
    }
}

impl Default for Logger {
    fn default() -> Self {
        Self::new()
    }
}

fn format_timestamp(t: SystemTime) -> String {
    let dur = t.duration_since(UNIX_EPOCH).unwrap_or_default();
    let secs = dur.as_secs();
    let millis = dur.subsec_millis();

    // Convert seconds since epoch to YYYY-MM-DD HH:MM:SS using a simple
    // algorithm (Gregorian calendar, valid for 1970-2100).
    let (year, month, day, hour, min, sec) = epoch_to_hms(secs);
    format!(
        "{year:04}-{month:02}-{day:02} {hour:02}:{min:02}:{sec:02}.{millis:03}"
    )
}

/// Convert Unix seconds to (year, month, day, hour, minute, second).
/// Civil calendar algorithm from Howard Hinnant (public domain).
fn epoch_to_hms(secs: u64) -> (u32, u32, u32, u32, u32, u32) {
    let total_secs = secs;
    let sec = (total_secs % 60) as u32;
    let total_min = total_secs / 60;
    let min = (total_min % 60) as u32;
    let total_hour = total_min / 60;
    let hour = (total_hour % 24) as u32;
    let days = total_hour / 24;

    // Days since 1970-01-01 -> civil date.
    let z = days + 719468;
    let era = if z >= 0 { z } else { z - 146096 } / 146097;
    let doe = z - era * 146097; // [0, 146096]
    let yoe = (doe - doe / 1460 + doe / 36524 - doe / 146096) / 365; // [0, 399]
    let y = yoe + era * 400;
    let doy = doe - (365 * yoe + yoe / 4 - yoe / 100); // [0, 365]
    let mp = (5 * doy + 2) / 153; // [0, 11]
    let d = doy - (153 * mp + 2) / 5 + 1; // [1, 31]
    let m = if mp < 10 { mp + 3 } else { mp - 9 }; // [1, 12]
    let y = if m <= 2 { y + 1 } else { y };
    (y as u32, m as u32, d as u32, hour, min, sec)
}

static LOGGER: OnceLock<Mutex<Logger>> = OnceLock::new();

fn logger() -> &'static Mutex<Logger> {
    LOGGER.get_or_init(|| Mutex::new(Logger::new()))
}

/// Initialize the debug logger.
///
/// # Safety
/// Callers must ensure `log_dir` and `level` point to valid memory of the
/// given lengths and contain UTF-8 text (no embedded NUL required — lengths
/// are explicit).
#[no_mangle]
pub unsafe extern "C" fn vox_log_init(
    log_dir: *const u8,
    log_dir_len: usize,
    level: *const u8,
    level_len: usize,
) {
    let log_dir_bytes = unsafe { std::slice::from_raw_parts(log_dir, log_dir_len) };
    let level_bytes = unsafe { std::slice::from_raw_parts(level, level_len) };

    let log_dir = match std::str::from_utf8(log_dir_bytes) {
        Ok(s) => s,
        Err(e) => {
            eprintln!("[vox-debug] invalid log_dir UTF-8: {e}");
            return;
        }
    };
    let level_str = std::str::from_utf8(level_bytes).unwrap_or("info");

    let mut logger = logger().lock().expect("logger mutex poisoned");
    logger.init(log_dir, level_str);
}

/// Log a debug message.
///
/// # Safety
/// Callers must ensure `tag` and `message` are valid null-terminated C strings.
#[no_mangle]
pub unsafe extern "C" fn vox_log_debug(tag: *const u8, tag_len: usize, message: *const u8, message_len: usize) {
    log_entry(LogLevel::Debug, tag, tag_len, message, message_len);
}

/// Log an info message.
#[no_mangle]
pub unsafe extern "C" fn vox_log_info(tag: *const u8, tag_len: usize, message: *const u8, message_len: usize) {
    log_entry(LogLevel::Info, tag, tag_len, message, message_len);
}

/// Log a warning message.
#[no_mangle]
pub unsafe extern "C" fn vox_log_warn(tag: *const u8, tag_len: usize, message: *const u8, message_len: usize) {
    log_entry(LogLevel::Warn, tag, tag_len, message, message_len);
}

/// Log an error message.
#[no_mangle]
pub unsafe extern "C" fn vox_log_error(tag: *const u8, tag_len: usize, message: *const u8, message_len: usize) {
    log_entry(LogLevel::Error, tag, tag_len, message, message_len);
}

/// Flush pending log writes to disk.
#[no_mangle]
pub unsafe extern "C" fn vox_log_flush() {
    let mut logger = logger().lock().expect("logger mutex poisoned");
    if let Some(w) = logger.writer.as_mut() {
        let _ = w.flush();
    }
}

/// Shut down the logger (close file handle).
#[no_mangle]
pub unsafe extern "C" fn vox_log_shutdown() {
    let mut logger = logger().lock().expect("logger mutex poisoned");
    if let Some(mut w) = logger.writer.take() {
        let _ = w.flush();
        let _ = w.into_inner();
    }
    logger.current_size = 0;
}

fn log_entry(
    level: LogLevel,
    tag: *const u8,
    tag_len: usize,
    message: *const u8,
    message_len: usize,
) {
    let tag = String::from_utf8_lossy(unsafe { std::slice::from_raw_parts(tag, tag_len) });
    let message =
        String::from_utf8_lossy(unsafe { std::slice::from_raw_parts(message, message_len) });

    let mut logger = logger().lock().expect("logger mutex poisoned");
    logger.write_entry(level, &tag, &message);
}

// ---------------------------------------------------------------------------
// Self-test: `cargo test` verifies the core logic without FFI.
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn log_level_from_str() {
        assert_eq!(LogLevel::from_str("debug"), LogLevel::Debug);
        assert_eq!(LogLevel::from_str("INFO"), LogLevel::Info);
        assert_eq!(LogLevel::from_str("warn"), LogLevel::Warn);
        assert_eq!(LogLevel::from_str("warning"), LogLevel::Warn);
        assert_eq!(LogLevel::from_str("error"), LogLevel::Error);
        assert_eq!(LogLevel::from_str("err"), LogLevel::Error);
        assert_eq!(LogLevel::from_str("bogus"), LogLevel::Info);
    }

    #[test]
    fn level_ordering_respected() {
        assert!(LogLevel::Debug.order() < LogLevel::Info.order());
        assert!(LogLevel::Info.order() < LogLevel::Warn.order());
        assert!(LogLevel::Warn.order() < LogLevel::Error.order());
    }

    #[test]
    fn as_str_values() {
        assert_eq!(LogLevel::Debug.as_str(), "DEBUG");
        assert_eq!(LogLevel::Info.as_str(), "INFO ");
        assert_eq!(LogLevel::Warn.as_str(), "WARN ");
        assert_eq!(LogLevel::Error.as_str(), "ERROR");
    }

    #[test]
    fn epoch_conversion_unix_epoch() {
        let (y, m, d, h, mi, s) = epoch_to_hms(0);
        assert_eq!((y, m, d, h, mi, s), (1970, 1, 1, 0, 0, 0));
    }

    #[test]
    fn epoch_conversion_large() {
        // Should not panic on any u64 input.
        let _ = epoch_to_hms(1_000_000_000);
        let _ = epoch_to_hms(u64::MAX);
    }

    #[test]
    fn format_timestamp_nonempty() {
        let ts = format_timestamp(SystemTime::now());
        assert!(!ts.is_empty());
        assert!(ts.contains('-'));
        assert!(ts.contains(':'));
    }
}
