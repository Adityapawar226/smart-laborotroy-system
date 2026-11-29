import re
import math

from modules.component_loader import calculate_parameter_status
# ==========================================================
# STEP 1: CLEAN REFERENCE TEXT
# ==========================================================

def _clean_reference_line(line):

    return (
        str(line)
        .strip()
        .strip('"')
        .strip("'")
        .replace("≥", ">=")
        .replace("≤", "<=")
        .replace("−", "-")
        .strip()
    )


# ==========================================================
# STEP 2: PARSE REFERENCE RULES
# ==========================================================

def _get_reference_rules(reference):

    if not reference:
        return []

    rules = []

    for raw_line in str(reference).splitlines():

        line = _clean_reference_line(raw_line)

        if not line or line == "-":
            continue

        # Format: Label : <100, Label : >=160
        match = re.match(
            r"^(.+?)\s*:\s*(<=|>=|<|>)\s*(-?\d+(?:\.\d+)?)$",
            line
        )

        if match:

            rules.append({
                "label": match.group(1).strip(),
                "operator": match.group(2),
                "value": float(match.group(3))
            })

            continue

        # Format: <30 Low, >=80 High
        match = re.match(
            r"^(<=|>=|<|>)\s*(-?\d+(?:\.\d+)?)\s+(.+)$",
            line
        )

        if match:

            rules.append({
                "label": match.group(3).strip(),
                "operator": match.group(1),
                "value": float(match.group(2))
            })

            continue

        # Format: Label : 10 - 20, or 10 - 20
        match = re.match(
            r"^(?:(.+?)\s*:\s*)?"
            r"(-?\d+(?:\.\d+)?)\s*[-–—]\s*"
            r"(-?\d+(?:\.\d+)?)$",
            line
        )

        if match:

            lower = float(match.group(2))
            upper = float(match.group(3))

            if lower > upper:
                continue

            rules.append({
                "label": (match.group(1) or "normal").strip(),
                "operator": "range",
                "lower": lower,
                "upper": upper
            })

    return rules


# ==========================================================
# STEP 3: DETERMINE STATUS FROM CATEGORY LABEL
# ==========================================================

def _get_status(label):

    label = str(label).strip().lower()

    # IMPORTANT:
    # Desirable/Low Risk is a NORMAL category.
    # Check it before checking the word "low".

    if "desirable/low risk" in label:
        return "normal"

    if "low risk" in label:
        return "normal"

    if "middle risk" in label:
        return "high"

    # Abnormal categories = RED

    if any(word in label for word in (
        "borderline",
        "elevated",
        "high",
        "low",
        "positive"
    )):
        return "high"

    # Normal categories = GREEN

    if any(word in label for word in (
        "normal",
        "desirable",
        "optimal"
    )):
        return "normal"

    # Unknown category
    return None


# ==========================================================
# STEP 4: MATCH RESULT WITH REFERENCE RULE
# ==========================================================

def _matches(value, rule):

    operator = rule["operator"]

    if operator == "<":
        return value < rule["value"]

    if operator == "<=":
        return value <= rule["value"]

    if operator == ">":
        return value > rule["value"]

    if operator == ">=":
        return value >= rule["value"]

    if operator == "range":
        return rule["lower"] <= value <= rule["upper"]

    return False


# ==========================================================
# STEP 5: CALCULATE STATUS
# ==========================================================

def _calculate_status(result, reference):

    try:

        value = float(str(result).strip())

        if not math.isfinite(value):
            return None

    except (ValueError, TypeError):

        return None

    rules = _get_reference_rules(reference)

    if not rules:
        return None

    for rule in rules:

        if _matches(value, rule):

            return _get_status(rule["label"])

    # No matching category
    return None


# ==========================================================
# STEP 6: VALIDATE DERIVED LIPID RESULTS
# ==========================================================

def _is_invalid_lipid_result(parameter, result):

    name = (
        parameter.get("parameter_name")
        or parameter.get("display_name")
        or parameter.get("name")
        or ""
    )

    name = str(name).strip().lower()

    # Only these derived lipid parameters are checked here.
    derived_lipids = {
        "ldl cholesterol",
        "non-hdl cholesterol",
        "ldl/hdl ratio",
        "total cholesterol/hdl ratio"
    }

    if name not in derived_lipids:
        return False

    try:

        value = float(str(result).strip())

        if not math.isfinite(value):
            return True

    except (ValueError, TypeError):

        return True

    # Negative derived lipid values are invalid.
    return value < 0


# ==========================================================
# STEP 7: APPLY STATUS TO REPORT STRUCTURE
# ==========================================================

def apply_reference_status(report_structure):

    for test in report_structure:

        for section in test.get("sections", []):

            for component in section.get("components", []):

                if component.get("component_type") not in (
                    "parameter",
                    "parameter_table",
                    "formula"
                ):
                    continue

                for parameter in component.get("parameters", []):

                    result = parameter.get("result")

                    parameter["display_result"] = result

                    if result in ("", None, "-"):
                        parameter["status"] = None
                        continue

                    # -----------------------------------
                    # STEP 1: Validate numeric result
                    # -----------------------------------

                    try:
                        value = float(result)

                        if not math.isfinite(value):
                            raise ValueError("Non-finite result")

                    except (ValueError, TypeError):
                        parameter["status"] = None
                        continue

                    # -----------------------------------
                    # STEP 2: Reject invalid derived
                    # lipid calculations
                    # -----------------------------------

                    name = (
                        parameter.get("parameter_name")
                        or parameter.get("display_name")
                        or parameter.get("name")
                        or ""
                    ).strip().lower()

                    derived_lipids = {
                        "ldl cholesterol",
                        "non-hdl cholesterol",
                        "ldl/hdl ratio",
                        "total cholesterol/hdl ratio"
                    }

                    if name in derived_lipids and value < 0:

                        parameter["status"] = "invalid"

                    else:

                        # -----------------------------------
                        # STEP 3: Use database numeric limits
                        # -----------------------------------

                        lower = parameter.get("reference_lower")
                        upper = parameter.get("reference_upper")

                        parameter["status"] = calculate_parameter_status(
                            result,
                            lower,
                            upper
                        )

                    print(
                        "[REFERENCE STATUS]",
                        name,
                        "| Result:", result,
                        "| Lower:", parameter.get("reference_lower"),
                        "| Upper:", parameter.get("reference_upper"),
                        "| Status:", parameter["status"]
                    )

    return report_structure