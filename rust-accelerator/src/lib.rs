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
        (Regex::new(r#"^\s*return\s+(0|None|False|True|\[\]|\{\}|"")\s*$"#).unwrap(), "returns constant"),
        (Regex::new(r#"^\s*pass\s*$"#).unwrap(), "pass statement"),
        (Regex::new(r#"^\s*\.\.\.\s*$"#).unwrap(), "ellipsis placeholder"),
        (Regex::new(r#"^\s*raise\s+NotImplementedError\s*$"#).unwrap(), "NotImplementedError"),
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
        (Regex::new(r#"(?i)^\s*#\s*removed for brevity"#).unwrap(), "removed code for brevity"),
        (Regex::new(r#"(?i)^\s*#\s*rest of implementation"#).unwrap(), "rest of implementation comment"),
        (Regex::new(r#"(?i)^\s*#\s*similar to above"#).unwrap(), "similar to above comment"),
        (Regex::new(r#"(?i)^\s*#\s*etc\.?$"#).unwrap(), "etc. comment"),
        (Regex::new(r#"(?i)^\s*#\s*and so on"#).unwrap(), "and so on comment"),
        (Regex::new(r#"(?i)^\s*#\s*omitted"#).unwrap(), "omitted comment"),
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
    let pattern = Regex::new(r"(?i)\b(sorry|apologize|apologise|apologies|my bad|i made a mistake|i was wrong)\b").unwrap();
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
        let caps_count = words.iter()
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
pub fn atomicity_score(files_count: usize, requirements_count: usize, goal_words: usize, complexity: &str) -> f64 {
    let complexity_points = match complexity {
        "S" => 1.0,
        "M" => 2.0,
        "L" => 3.0,
        _ => 2.0,
    };

    (files_count as f64 * 2.0) +
    (requirements_count as f64 * 2.0) +
    (goal_words as f64 * 0.2) +
    (complexity_points * 1.5)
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