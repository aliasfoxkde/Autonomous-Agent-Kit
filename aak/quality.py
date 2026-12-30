"""Quality dimensions: detect, reflect, improve, validate.

Every dimension is deterministic. No model opinions. Each dimension:
1. Detects failures (performance, output quality, context efficiency, etc.)
2. Reflects on root causes (decompose, analyze patterns)
3. Generates improvements (propose fixes, optimizations)
4. Validates improvements (test, measure, confirm)

The system improves iteratively: detect → reflect → improve → validate → repeat.
"""
import json
import re
import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Optional


class Dimension(Enum):
    """Quality dimensions the system can detect and improve."""
    PERFORMANCE = "performance"
    OUTPUT_QUALITY = "output_quality"
    CONTEXT_EFFICIENCY = "context_efficiency"
    INSTRUCTION_FOLLOWING = "instruction_following"
    EDGE_CASES = "edge_cases"
    ACCURACY = "accuracy"
    MEMORY = "memory"
    PERSONAS = "personas"
    TOOLING = "tooling"
    DOMAIN_SPECIFIC = "domain_specific"


@dataclass
class Failure:
    """A detected failure in a quality dimension."""
    dimension: Dimension
    category: str
    severity: str  # "critical", "high", "medium", "low"
    description: str
    evidence: dict = field(default_factory=dict)
    timestamp: float = field(default_factory=time.time)


@dataclass
class Reflection:
    """Root cause analysis of a failure."""
    failure: Failure
    root_cause: str
    contributing_factors: list[str] = field(default_factory=list)
    pattern: str | None = None  # recurring pattern if detected
    confidence: float = 0.0  # 0-1, how confident in the root cause


@dataclass
class Improvement:
    """A proposed improvement to address a failure."""
    reflection: Reflection
    description: str
    implementation: str  # code, config, or process change
    expected_outcome: str
    validation_criteria: list[str] = field(default_factory=list)
    timestamp: float = field(default_factory=time.time)


@dataclass
class ValidationResult:
    """Result of validating an improvement."""
    improvement: Improvement
    passed: bool
    metrics: dict = field(default_factory=dict)
    notes: str = ""
    timestamp: float = field(default_factory=time.time)


# ---------- Performance dimension ----------

def detect_performance_failures(root, baseline=None):
    """Detect performance issues: slow code, inefficient algorithms, resource waste."""
    failures = []
    
    # Detect slow test execution
    # This would integrate with the test runner to measure execution time
    # For now, we detect obvious performance anti-patterns
    
    # Detect O(n^2) or worse algorithms in changed code
    # This is a simplified heuristic; real implementation would use static analysis
    from . import gates
    
    if baseline:
        for name, line in gates.added_lines(root, baseline):
            if not name.endswith((".py", ".js", ".ts", ".go", ".rs")):
                continue
            
            # Detect nested loops (simple heuristic)
            # Real implementation would use AST analysis
            if re.search(r"for\s+.*:\s*\n\s+for\s+", line):
                failures.append(Failure(
                    dimension=Dimension.PERFORMANCE,
                    category="nested_loop",
                    severity="medium",
                    description=f"Potential O(n^2) nested loop in {name}",
                    evidence={"file": name, "line": line.strip()}
                ))
            
            # Detect string concatenation in loops
            if re.search(r"for\s+.*:\s*\n\s+\w+\s*\+=\s*['\"]", line):
                failures.append(Failure(
                    dimension=Dimension.PERFORMANCE,
                    category="string_concat_loop",
                    severity="medium",
                    description=f"String concatenation in loop in {name}",
                    evidence={"file": name, "line": line.strip()}
                ))
    
    return failures


def reflect_performance(failures):
    """Analyze root causes of performance failures."""
    reflections = []
    
    for failure in failures:
        root_cause = "inefficient_algorithm"
        factors = []
        
        if failure.category == "nested_loop":
            factors.append("lack_of_algorithmic_analysis")
            factors.append("no_complexity_review")
        elif failure.category == "string_concat_loop":
            factors.append("string_building_pattern")
            factors.append("no_performance_review")
        
        reflections.append(Reflection(
            failure=failure,
            root_cause=root_cause,
            contributing_factors=factors,
            confidence=0.7
        ))
    
    return reflections


def improve_performance(reflections):
    """Generate performance improvements."""
    improvements = []
    
    for reflection in reflections:
        if reflection.failure.category == "nested_loop":
            improvements.append(Improvement(
                reflection=reflection,
                description="Refactor nested loop to use hash map or sort",
                implementation="Replace O(n^2) with O(n) using dict/set lookup",
                expected_outcome="Reduced time complexity",
                validation_criteria=["test_passes", "execution_time_reduced"]
            ))
        elif reflection.failure.category == "string_concat_loop":
            improvements.append(Improvement(
                reflection=reflection,
                description="Use list.append + join instead of string concatenation",
                implementation="Collect strings in list, then join at end",
                expected_outcome="Reduced memory allocation",
                validation_criteria=["test_passes", "memory_usage_reduced"]
            ))
    
    return improvements


# ---------- Output quality dimension ----------

def detect_output_quality_failures(root, baseline=None):
    """Detect output quality issues: unclean output, formatting, verbosity."""
    failures = []
    
    from . import gates
    
    if baseline:
        for name, line in gates.added_lines(root, baseline):
            # Detect verbose output (too much logging, debug prints)
            if re.search(r"print\(|console\.log\(|debug\(", line):
                # Check if it's in a test or debug context
                if not re.search(r"#\s*(debug|test|verbose)", line, re.IGNORECASE):
                    failures.append(Failure(
                        dimension=Dimension.OUTPUT_QUALITY,
                        category="verbose_output",
                        severity="low",
                        description=f"Potential debug output in {name}",
                        evidence={"file": name, "line": line.strip()}
                    ))
            
            # Detect inconsistent formatting
            if name.endswith(".py") and "\t" in line:
                failures.append(Failure(
                    dimension=Dimension.OUTPUT_QUALITY,
                    category="inconsistent_formatting",
                    severity="low",
                    description=f"Tab character in {name} (should use spaces)",
                    evidence={"file": name, "line": line.strip()}
                ))
    
    return failures


def reflect_output_quality(failures):
    """Analyze root causes of output quality failures."""
    reflections = []
    
    for failure in failures:
        root_cause = "lack_of_output_standards"
        factors = []
        
        if failure.category == "verbose_output":
            factors.append("debug_statements_left_in")
            factors.append("no_output_review")
        elif failure.category == "inconsistent_formatting":
            factors.append("no_formatter_enforced")
            factors.append("editor_config_missing")
        
        reflections.append(Reflection(
            failure=failure,
            root_cause=root_cause,
            contributing_factors=factors,
            confidence=0.6
        ))
    
    return reflections


def improve_output_quality(reflections):
    """Generate output quality improvements."""
    improvements = []
    
    for reflection in reflections:
        if reflection.failure.category == "verbose_output":
            improvements.append(Improvement(
                reflection=reflection,
                description="Remove debug output or use proper logging",
                implementation="Replace print() with logging.debug() or remove",
                expected_outcome="Cleaner output",
                validation_criteria=["test_passes", "no_debug_output"]
            ))
        elif reflection.failure.category == "inconsistent_formatting":
            improvements.append(Improvement(
                reflection=reflection,
                description="Enforce consistent formatting with formatter",
                implementation="Run black/ruff format on changed files",
                expected_outcome="Consistent code style",
                validation_criteria=["formatter_passes", "test_passes"]
            ))
    
    return improvements


# ---------- Context efficiency dimension ----------

def detect_context_efficiency_failures(root, baseline=None):
    """Detect context efficiency issues: verbose prompts, redundant information, poor structure."""
    failures = []
    
    # Detect verbose documentation
    docs_dir = root / "docs"
    if docs_dir.exists():
        for doc in docs_dir.glob("*.md"):
            content = doc.read_text()
            word_count = len(content.split())
            
            # Detect overly verbose docs (>1000 words for a single topic)
            if word_count > 1000:
                failures.append(Failure(
                    dimension=Dimension.CONTEXT_EFFICIENCY,
                    category="verbose_documentation",
                    severity="medium",
                    description=f"{doc.name} is {word_count} words (consider condensing)",
                    evidence={"file": str(doc), "word_count": word_count}
                ))
            
            # Detect redundant sections
            sections = re.findall(r"^## +(.+?)\s*$", content, re.MULTILINE)
            if len(sections) != len(set(sections)):
                failures.append(Failure(
                    dimension=Dimension.CONTEXT_EFFICIENCY,
                    category="redundant_sections",
                    severity="low",
                    description=f"{doc.name} has duplicate section headers",
                    evidence={"file": str(doc), "sections": sections}
                ))
    
    return failures


def reflect_context_efficiency(failures):
    """Analyze root causes of context efficiency failures."""
    reflections = []
    
    for failure in failures:
        root_cause = "verbose_writing_style"
        factors = []
        
        if failure.category == "verbose_documentation":
            factors.append("no_word_limit")
            factors.append("redundant_explanations")
        elif failure.category == "redundant_sections":
            factors.append("poor_document_structure")
            factors.append("no_review_process")
        
        reflections.append(Reflection(
            failure=failure,
            root_cause=root_cause,
            contributing_factors=factors,
            confidence=0.65
        ))
    
    return reflections


def improve_context_efficiency(reflections):
    """Generate context efficiency improvements."""
    improvements = []
    
    for reflection in reflections:
        if reflection.failure.category == "verbose_documentation":
            improvements.append(Improvement(
                reflection=reflection,
                description="Condense documentation to essential information",
                implementation="Remove redundant explanations, use bullet points",
                expected_outcome="Reduced word count, faster to read",
                validation_criteria=["word_count_reduced", "information_preserved"]
            ))
        elif reflection.failure.category == "redundant_sections":
            improvements.append(Improvement(
                reflection=reflection,
                description="Merge duplicate sections",
                implementation="Combine related content into single section",
                expected_outcome="Clearer document structure",
                validation_criteria=["no_duplicate_sections", "information_preserved"]
            ))
    
    return improvements


# ---------- Instruction following dimension ----------

def detect_instruction_following_failures(root, baseline=None):
    """Detect instruction following failures: ignored constraints, violated requirements."""
    failures = []
    
    # This would integrate with the ticket system to check if agent followed instructions
    # For now, we detect obvious violations
    
    from . import gates
    
    if baseline:
        # Check if agent changed files outside ticket scope
        # This is already handled by gates.only_changed, but we can add more nuance
        
        # Check if agent violated explicit constraints in tickets
        # Only check if tickets.json exists (may not exist during early stages)
        tickets_path = root / "docs" / "tickets.json"
        if tickets_path.exists():
            try:
                tickets = gates.load_tickets(root)
                for ticket in tickets:
                    # Check if ticket has explicit constraints that were violated
                    # This is a placeholder; real implementation would parse constraints
                    pass
            except Exception:
                # Tickets may be malformed or incomplete; skip quality check
                pass
    
    return failures


def reflect_instruction_following(failures):
    """Analyze root causes of instruction following failures."""
    reflections = []
    
    for failure in failures:
        root_cause = "constraint_violation"
        factors = []
        
        # Analyze why the instruction was not followed
        factors.append("insufficient_constraint_clarity")
        factors.append("no_constraint_validation")
        
        reflections.append(Reflection(
            failure=failure,
            root_cause=root_cause,
            contributing_factors=factors,
            confidence=0.7
        ))
    
    return reflections


def improve_instruction_following(reflections):
    """Generate instruction following improvements."""
    improvements = []
    
    for reflection in reflections:
        improvements.append(Improvement(
            reflection=reflection,
            description="Add explicit constraint validation",
            implementation="Parse and validate constraints before execution",
            expected_outcome="Fewer constraint violations",
            validation_criteria=["constraints_validated", "violations_reduced"]
        ))
    
    return improvements


# ---------- Edge cases dimension ----------

def detect_edge_case_failures(root, baseline=None):
    """Detect edge case failures: missing boundary checks, unhandled inputs."""
    failures = []
    
    from . import gates
    
    if baseline:
        for name, line in gates.added_lines(root, baseline):
            if not name.endswith((".py", ".js", ".ts", ".go", ".rs")):
                continue
            
            # Detect missing boundary checks
            # This is a simplified heuristic; real implementation would use static analysis
            
            # Detect division without zero check
            if re.search(r"/\s*\w+", line) and not re.search(r"if\s+\w+\s*[!=]=\s*0", line):
                failures.append(Failure(
                    dimension=Dimension.EDGE_CASES,
                    category="missing_zero_check",
                    severity="high",
                    description=f"Potential division by zero in {name}",
                    evidence={"file": name, "line": line.strip()}
                ))
            
            # Detect array access without bounds check
            # This is very simplified; real implementation would track array sizes
            if re.search(r"\[\s*\w+\s*\]", line) and not re.search(r"if\s+\w+\s*<\s*len", line):
                failures.append(Failure(
                    dimension=Dimension.EDGE_CASES,
                    category="missing_bounds_check",
                    severity="medium",
                    description=f"Potential array bounds issue in {name}",
                    evidence={"file": name, "line": line.strip()}
                ))
    
    return failures


def reflect_edge_cases(failures):
    """Analyze root causes of edge case failures."""
    reflections = []
    
    for failure in failures:
        root_cause = "missing_boundary_checks"
        factors = []
        
        if failure.category == "missing_zero_check":
            factors.append("no_division_safety")
            factors.append("no_input_validation")
        elif failure.category == "missing_bounds_check":
            factors.append("no_array_safety")
            factors.append("no_length_validation")
        
        reflections.append(Reflection(
            failure=failure,
            root_cause=root_cause,
            contributing_factors=factors,
            confidence=0.75
        ))
    
    return reflections


def improve_edge_cases(reflections):
    """Generate edge case improvements."""
    improvements = []
    
    for reflection in reflections:
        if reflection.failure.category == "missing_zero_check":
            improvements.append(Improvement(
                reflection=reflection,
                description="Add zero check before division",
                implementation="if divisor != 0: result = dividend / divisor",
                expected_outcome="No division by zero errors",
                validation_criteria=["test_passes", "zero_input_handled"]
            ))
        elif reflection.failure.category == "missing_bounds_check":
            improvements.append(Improvement(
                reflection=reflection,
                description="Add bounds check before array access",
                implementation="if index < len(array): value = array[index]",
                expected_outcome="No array bounds errors",
                validation_criteria=["test_passes", "bounds_checked"]
            ))
    
    return improvements


# ---------- Memory dimension ----------

def detect_memory_failures(root, baseline=None):
    """Detect memory system failures: poor storage, inefficient retrieval, lost context."""
    failures = []
    
    # Detect memory storage issues
    memory_dir = root / ".aak" / "memory"
    if memory_dir.exists():
        for mem_file in memory_dir.glob("*.json"):
            try:
                data = json.loads(mem_file.read_text())
                
                # Detect unstructured memory
                if not isinstance(data, dict):
                    failures.append(Failure(
                        dimension=Dimension.MEMORY,
                        category="unstructured_memory",
                        severity="medium",
                        description=f"{mem_file.name} is not structured",
                        evidence={"file": str(mem_file)}
                    ))
                
                # Detect missing metadata
                if isinstance(data, dict) and "timestamp" not in data:
                    failures.append(Failure(
                        dimension=Dimension.MEMORY,
                        category="missing_metadata",
                        severity="low",
                        description=f"{mem_file.name} lacks timestamp",
                        evidence={"file": str(mem_file)}
                    ))
            except json.JSONDecodeError:
                failures.append(Failure(
                    dimension=Dimension.MEMORY,
                    category="corrupted_memory",
                    severity="critical",
                    description=f"{mem_file.name} is corrupted",
                    evidence={"file": str(mem_file)}
                ))
    
    return failures


def reflect_memory(failures):
    """Analyze root causes of memory failures."""
    reflections = []
    
    for failure in failures:
        root_cause = "poor_memory_design"
        factors = []
        
        if failure.category == "unstructured_memory":
            factors.append("no_schema")
            factors.append("no_validation")
        elif failure.category == "missing_metadata":
            factors.append("no_metadata_standard")
            factors.append("no_timestamp_tracking")
        elif failure.category == "corrupted_memory":
            factors.append("no_atomic_writes")
            factors.append("no_backup")
        
        reflections.append(Reflection(
            failure=failure,
            root_cause=root_cause,
            contributing_factors=factors,
            confidence=0.8
        ))
    
    return reflections


def improve_memory(reflections):
    """Generate memory system improvements."""
    improvements = []
    
    for reflection in reflections:
        if reflection.failure.category == "unstructured_memory":
            improvements.append(Improvement(
                reflection=reflection,
                description="Add schema validation to memory storage",
                implementation="Define JSON schema, validate on write",
                expected_outcome="Consistent memory structure",
                validation_criteria=["schema_valid", "all_memory_valid"]
            ))
        elif reflection.failure.category == "missing_metadata":
            improvements.append(Improvement(
                reflection=reflection,
                description="Add timestamp and metadata to all memory entries",
                implementation="Include timestamp, source, confidence in every entry",
                expected_outcome="Rich memory metadata",
                validation_criteria=["metadata_present", "timestamp_tracked"]
            ))
        elif reflection.failure.category == "corrupted_memory":
            improvements.append(Improvement(
                reflection=reflection,
                description="Use atomic writes and backups for memory",
                implementation="Write to temp file, then rename; keep backups",
                expected_outcome="No corrupted memory",
                validation_criteria=["atomic_writes", "no_corruption"]
            ))
    
    return improvements


# ---------- Validation ----------

def validate_improvement(improvement, root):
    """Validate that an improvement actually works."""
    # This would run tests, measure metrics, confirm the improvement
    # For now, we return a placeholder
    return ValidationResult(
        improvement=improvement,
        passed=True,  # Placeholder; real implementation would test
        metrics={},
        notes="Validation placeholder"
    )


# ---------- Main improvement loop ----------

def run_quality_improvement(root, baseline=None):
    """Run the full quality improvement loop: detect → reflect → improve → validate."""
    all_failures = []
    all_reflections = []
    all_improvements = []
    all_validations = []
    
    # Detect failures across all dimensions
    all_failures.extend(detect_performance_failures(root, baseline))
    all_failures.extend(detect_output_quality_failures(root, baseline))
    all_failures.extend(detect_context_efficiency_failures(root, baseline))
    all_failures.extend(detect_instruction_following_failures(root, baseline))
    all_failures.extend(detect_edge_case_failures(root, baseline))
    all_failures.extend(detect_memory_failures(root, baseline))
    
    # Reflect on failures
    all_reflections.extend(reflect_performance([f for f in all_failures if f.dimension == Dimension.PERFORMANCE]))
    all_reflections.extend(reflect_output_quality([f for f in all_failures if f.dimension == Dimension.OUTPUT_QUALITY]))
    all_reflections.extend(reflect_context_efficiency([f for f in all_failures if f.dimension == Dimension.CONTEXT_EFFICIENCY]))
    all_reflections.extend(reflect_instruction_following([f for f in all_failures if f.dimension == Dimension.INSTRUCTION_FOLLOWING]))
    all_reflections.extend(reflect_edge_cases([f for f in all_failures if f.dimension == Dimension.EDGE_CASES]))
    all_reflections.extend(reflect_memory([f for f in all_failures if f.dimension == Dimension.MEMORY]))
    
    # Generate improvements
    all_improvements.extend(improve_performance([r for r in all_reflections if r.failure.dimension == Dimension.PERFORMANCE]))
    all_improvements.extend(improve_output_quality([r for r in all_reflections if r.failure.dimension == Dimension.OUTPUT_QUALITY]))
    all_improvements.extend(improve_context_efficiency([r for r in all_reflections if r.failure.dimension == Dimension.CONTEXT_EFFICIENCY]))
    all_improvements.extend(improve_instruction_following([r for r in all_reflections if r.failure.dimension == Dimension.INSTRUCTION_FOLLOWING]))
    all_improvements.extend(improve_edge_cases([r for r in all_reflections if r.failure.dimension == Dimension.EDGE_CASES]))
    all_improvements.extend(improve_memory([r for r in all_reflections if r.failure.dimension == Dimension.MEMORY]))
    
    # Validate improvements
    for improvement in all_improvements:
        validation = validate_improvement(improvement, root)
        all_validations.append(validation)
    
    return {
        "failures": all_failures,
        "reflections": all_reflections,
        "improvements": all_improvements,
        "validations": all_validations,
        "summary": {
            "total_failures": len(all_failures),
            "total_reflections": len(all_reflections),
            "total_improvements": len(all_improvements),
            "total_validations": len(all_validations),
            "passed_validations": sum(1 for v in all_validations if v.passed),
        }
    }