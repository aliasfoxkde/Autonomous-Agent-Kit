#![deny(warnings)]

use regex::Regex;
use serde::{Deserialize, Serialize};

#[derive(Debug, Serialize, Deserialize)]
pub struct Violation {
    pub line: usize,
    pub description: String,
}

/// Detect stub patterns in code
pub fn detect_stubs(code: &str) -> Vec<Violation> {
    let patterns = vec![
        (
            Regex::new(r#"^\s*return\s+(0|None|False|True|\[\]|\{\}|"")\s*$"#).unwrap(),
            "returns constant",
        ),
        (Regex::new(r#"^\s*pass\s*$"#).unwrap(), "pass statement"),
        (
            Regex::new(r#"^\s*\.\.\.\s*$"#).unwrap(),
            "ellipsis placeholder",
        ),
        (
            Regex::new(r#"^\s*raise\s+NotImplementedError\s*$"#).unwrap(),
            "NotImplementedError",
        ),
        (Regex::new(r#"^\s*#\s*TODO"#).unwrap(), "TODO comment"),
        (Regex::new(r#"^\s*#\s*FIXME"#).unwrap(), "FIXME comment"),
    ];

    let mut violations = Vec::new();
    for (i, line) in code.lines().enumerate() {
        for (pattern, description) in &patterns {
            if pattern.is_match(line) {
                violations.push(Violation {
                    line: i + 1,
                    description: description.to_string(),
                });
            }
        }
    }
    violations
}

/// Detect laziness patterns in code
pub fn detect_laziness(code: &str) -> Vec<Violation> {
    let patterns = vec![
        (
            Regex::new(r#"(?i)^\s*#\s*removed for brevity"#).unwrap(),
            "removed code for brevity",
        ),
        (
            Regex::new(r#"(?i)^\s*#\s*rest of implementation"#).unwrap(),
            "rest of implementation comment",
        ),
        (
            Regex::new(r#"(?i)^\s*#\s*similar to above"#).unwrap(),
            "similar to above comment",
        ),
        (
            Regex::new(r#"(?i)^\s*#\s*etc\.?$"#).unwrap(),
            "etc. comment",
        ),
        (
            Regex::new(r#"(?i)^\s*#\s*and so on"#).unwrap(),
            "and so on comment",
        ),
        (
            Regex::new(r#"(?i)^\s*#\s*omitted"#).unwrap(),
            "omitted comment",
        ),
    ];

    let mut violations = Vec::new();
    for (i, line) in code.lines().enumerate() {
        for (pattern, description) in &patterns {
            if pattern.is_match(line) {
                violations.push(Violation {
                    line: i + 1,
                    description: description.to_string(),
                });
            }
        }
    }
    violations
}

/// Detect apology signals in text
pub fn detect_apology(text: &str) -> bool {
    let pattern = Regex::new(
        r"(?i)\b(sorry|apologize|apologise|apologies|my bad|i made a mistake|i was wrong)\b",
    )
    .unwrap();
    pattern.is_match(text)
}

/// Detect frustration signals in text
pub fn detect_frustration(text: &str) -> bool {
    let patterns = vec![
        Regex::new(r"(?i)\b(i told you|stop|useless|broken|this is wrong|why are you)\b").unwrap(),
        Regex::new(r"[!?]{3,}").unwrap(),
    ];

    for pattern in &patterns {
        if pattern.is_match(text) {
            return true;
        }
    }

    // Check caps ratio
    let words: Vec<&str> = text.split_whitespace().collect();
    if !words.is_empty() {
        let caps_count = words
            .iter()
            .filter(|w| w.chars().all(|c| c.is_uppercase()) && w.len() > 1)
            .count();
        let ratio = caps_count as f64 / words.len() as f64;
        if ratio > 0.3 {
            return true;
        }
    }

    false
}

/// Calculate atomicity score for a ticket
pub fn atomicity_score(
    files_count: usize,
    requirements_count: usize,
    goal_words: usize,
    complexity: &str,
) -> f64 {
    let complexity_points = match complexity {
        "S" => 1.0,
        "M" => 2.0,
        "L" => 3.0,
        _ => 2.0,
    };

    (files_count as f64 * 2.0)
        + (requirements_count as f64 * 2.0)
        + (goal_words as f64 * 0.2)
        + (complexity_points * 1.5)
}

// ---------- C FFI ----------
// Every JSON-returning function allocates a CString that the caller must free
// with `aak_accelerator_free`. Bool/double functions return by value.

/// Serialize stub violations to a JSON string the caller must free.
///
/// # Safety
/// `code_ptr` must point to `code_len` readable bytes of UTF-8 (or any bytes;
/// invalid UTF-8 yields an empty string). The returned pointer must be freed
/// with `aak_accelerator_free`.
#[no_mangle]
pub unsafe extern "C" fn aak_detect_stubs_json(
    code_ptr: *const u8,
    code_len: usize,
) -> *mut std::ffi::c_char {
    let code = unsafe { std::slice::from_raw_parts(code_ptr, code_len) };
    let code_str = std::str::from_utf8(code).unwrap_or("");
    let violations = detect_stubs(code_str);
    let json = serde_json::to_string(&violations).unwrap_or_else(|_| "[]".to_string());
    std::ffi::CString::new(json)
        .unwrap_or_else(|_| std::ffi::CString::new("[]").unwrap())
        .into_raw()
}

/// Serialize laziness violations to a JSON string the caller must free.
///
/// # Safety
/// `code_ptr` must point to `code_len` readable bytes (invalid UTF-8 yields an
/// empty string). The returned pointer must be freed with `aak_accelerator_free`.
#[no_mangle]
pub unsafe extern "C" fn aak_detect_laziness_json(
    code_ptr: *const u8,
    code_len: usize,
) -> *mut std::ffi::c_char {
    let code = unsafe { std::slice::from_raw_parts(code_ptr, code_len) };
    let code_str = std::str::from_utf8(code).unwrap_or("");
    let violations = detect_laziness(code_str);
    let json = serde_json::to_string(&violations).unwrap_or_else(|_| "[]".to_string());
    std::ffi::CString::new(json)
        .unwrap_or_else(|_| std::ffi::CString::new("[]").unwrap())
        .into_raw()
}

/// Detect apology signals; returns true when found.
///
/// # Safety
/// `text_ptr` must point to `text_len` readable bytes (invalid UTF-8 yields an
/// empty string, which is never an apology).
#[no_mangle]
pub unsafe extern "C" fn aak_detect_apology(text_ptr: *const u8, text_len: usize) -> bool {
    let text = unsafe { std::slice::from_raw_parts(text_ptr, text_len) };
    let text_str = std::str::from_utf8(text).unwrap_or("");
    detect_apology(text_str)
}

/// Detect frustration signals; returns true when found.
///
/// # Safety
/// `text_ptr` must point to `text_len` readable bytes (invalid UTF-8 yields an
/// empty string, which is never frustration).
#[no_mangle]
pub unsafe extern "C" fn aak_detect_frustration(text_ptr: *const u8, text_len: usize) -> bool {
    let text = unsafe { std::slice::from_raw_parts(text_ptr, text_len) };
    let text_str = std::str::from_utf8(text).unwrap_or("");
    detect_frustration(text_str)
}

/// Calculate atomicity score.
///
/// # Safety
/// `complexity_ptr` must point to `complexity_len` readable bytes (invalid
/// UTF-8 falls back to the "M" default).
#[no_mangle]
pub unsafe extern "C" fn aak_atomicity_score(
    files: i32,
    reqs: i32,
    words: i32,
    complexity_ptr: *const u8,
    complexity_len: usize,
) -> f64 {
    let complexity = unsafe { std::slice::from_raw_parts(complexity_ptr, complexity_len) };
    let complexity_str = std::str::from_utf8(complexity).unwrap_or("M");
    atomicity_score(
        files as usize,
        reqs as usize,
        words as usize,
        complexity_str,
    )
}

/// Free a CString returned by one of the JSON functions.
///
/// # Safety
/// `ptr` must be either null or a pointer previously returned by
/// `aak_detect_stubs_json` or `aak_detect_laziness_json` and not yet freed.
#[no_mangle]
pub unsafe extern "C" fn aak_accelerator_free(ptr: *mut std::ffi::c_char) {
    if !ptr.is_null() {
        drop(std::ffi::CString::from_raw(ptr));
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_detect_stubs() {
        let code = "def add(a, b):\n    # TODO: implement\n    return 0\n";
        let violations = detect_stubs(code);
        assert_eq!(violations.len(), 2);
        assert_eq!(violations[0].line, 2);
        assert_eq!(violations[1].line, 3);
    }

    #[test]
    fn test_detect_laziness() {
        let code = "# removed for brevity\n# etc.\n";
        let violations = detect_laziness(code);
        assert_eq!(violations.len(), 2);
    }

    #[test]
    fn test_detect_apology() {
        assert!(detect_apology("sorry, my mistake"));
        assert!(detect_apology("I apologize for the error"));
        assert!(!detect_apology("this is correct"));
    }

    #[test]
    fn test_detect_frustration() {
        assert!(detect_frustration("this is USELESS"));
        assert!(detect_frustration("stop doing this"));
        assert!(detect_frustration("why are you so slow!!!"));
        assert!(!detect_frustration("this is fine"));
    }

    #[test]
    fn test_atomicity_score() {
        let score = atomicity_score(3, 2, 100, "M");
        assert!(score > 16.0); // Should exceed the threshold
    }
}
