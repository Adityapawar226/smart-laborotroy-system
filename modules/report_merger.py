import json

from modules.component_loader import calculate_parameter_status


def _parse_table_values(saved_value):
    """
    Safely parse saved custom table results.

    Expected format:
        [
            [None, "+", "+", "-", "-"],
            [None, "+", "+", "+", "-"]
        ]

    Returns a list of rows.
    """

    if saved_value is None or saved_value == "":
        return []

    # Already parsed JSON
    if isinstance(saved_value, list):
        parsed_value = saved_value

    # JSON stored as text in MySQL
    elif isinstance(saved_value, (str, bytes, bytearray)):
        try:
            parsed_value = json.loads(saved_value)
        except (json.JSONDecodeError, TypeError, UnicodeDecodeError):
            return []

    else:
        return []

    if not isinstance(parsed_value, list):
        return []

    # Validate table rows
    valid_rows = []

    for row in parsed_value:

        if isinstance(row, list):
            valid_rows.append(row)

        else:
            return []

    return valid_rows


def merge_results(
    report_structure,
    saved_results,
    component_results,
):
    """
    Merge saved patient results into configured report structure.

    Important:
    1. Never remove configured parameters.
    2. Preserve reference ranges loaded by component_loader.
    3. Preserve interpretations.
    4. Preserve formula configuration.
    5. Do not overwrite configured values with empty saved values.
    6. Merge custom table results without modifying table configuration.
    """

    saved_results = saved_results or {}
    component_results = component_results or {}

    # Normalize component result keys.
    normalized_component_results = {
        str(key): value
        for key, value in component_results.items()
    }

    for test in report_structure:

        for section in test.get("sections", []):

            for component in section.get("components", []):

                component_type = component.get("component_type")

                # =========================================
                # DICTIONARY / DROPDOWN COMPONENT
                # =========================================

                if component_type in (
                    "dictionary_result",
                    "dictionary",
                ):

                    component_id = component.get(
                        "component_id",
                        component.get("id"),
                    )

                    component["selected_value"] = (
                        normalized_component_results.get(
                            str(component_id),
                            "",
                        ) or ""
                    )

                    continue

                # =========================================
                # CUSTOM TABLE COMPONENT
                # =========================================

                if component_type == "table":

                    component_id = component.get(
                        "component_id",
                        component.get("id"),
                    )

                    saved_value = normalized_component_results.get(
                        str(component_id)
                    )

                    component["table_values"] = _parse_table_values(
                        saved_value
                    )

                    continue

                # =========================================
                # PARAMETER COMPONENT
                # =========================================

                if component_type not in (
                    "parameter",
                    "parameter_table",
                    "formula",
                ):
                    continue

                for parameter in component.get("parameters", []):

                    parameter_id = parameter.get("parameter_id")

                    if parameter_id is None:
                        continue

                    # Preserve configured values.
                    configured_reference = (
                        parameter.get("reference_text") or ""
                    )

                    configured_range = (
                        parameter.get("reference_range") or ""
                    )

                    configured_interpretation = (
                        parameter.get("interpretation")
                        or parameter.get("reference_interpretation")
                        or ""
                    )

                    # =====================================
                    # FIND SAVED RESULT
                    # =====================================

                    saved = saved_results.get(parameter_id)

                    if saved is None:
                        saved = saved_results.get(str(parameter_id))

                    # No saved result:
                    # Keep configured parameter visible.
                    if not saved:

                        parameter.setdefault("result", "")
                        parameter.setdefault("display_result", "")

                        parameter["reference_text"] = (
                            configured_reference
                        )

                        parameter["reference_range"] = (
                            configured_range
                        )

                        parameter["interpretation"] = (
                            configured_interpretation
                        )

                        continue

                    # =====================================
                    # RESULT VALUE
                    # =====================================

                    result_value = saved.get(
                        "result_value",
                        saved.get("result", ""),
                    )

                    if result_value is not None:
                        parameter["result"] = result_value

                    parameter["display_result"] = (
                        parameter.get("result", "")
                    )

                    # =====================================
                    # UNIT
                    # =====================================

                    if saved.get("unit"):
                        parameter["unit"] = saved["unit"]

                    # =====================================
                    # REFERENCE TEXT
                    # =====================================

                    parameter["reference_text"] = (
                        saved.get("reference_text")
                        or configured_reference
                    )

                    parameter["reference_range"] = (
                        saved.get("reference_range")
                        or configured_range
                    )

                    # =====================================
                    # INTERPRETATION
                    # =====================================

                    parameter["interpretation"] = (
                        saved.get("interpretation")
                        or saved.get("reference_interpretation")
                        or configured_interpretation
                    )

                    # =====================================
                    # NUMERIC REFERENCE LIMITS
                    # =====================================

                    if saved.get("reference_lower") is not None:
                        parameter["reference_lower"] = (
                            saved["reference_lower"]
                        )

                    if saved.get("reference_upper") is not None:
                        parameter["reference_upper"] = (
                            saved["reference_upper"]
                        )

                    # =====================================
                    # ENTRY MODE
                    # =====================================

                    parameter["entry_mode"] = (
                        saved.get("entry_mode", "")
                    )

                    # =====================================
                    # HIGH / LOW STATUS
                    # =====================================

                    parameter["status"] = calculate_parameter_status(
                        parameter.get("result"),
                        parameter.get("reference_lower"),
                        parameter.get("reference_upper"),
                    )

    return report_structure