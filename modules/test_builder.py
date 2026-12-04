
from flask import (
    Blueprint,
    render_template,
    request,
    redirect,
    url_for,
    flash,
    session,
    current_app,
)
from database import get_db
import json
import os
import time
from pathlib import Path

from decimal import Decimal, InvalidOperation
import pymysql
from dotenv import load_dotenv

from modules.formula_engine import calculate_formula

load_dotenv()

test_builder_bp = Blueprint(
    "test_builder",
    __name__,
    template_folder="../templates/test_builder"
)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DB_SSL_CA = PROJECT_ROOT / "aiven-ca.pem"




    


    
def can_access_lab(target_lab_id, allow_global=True):
    """
    Check whether the logged-in user can access data
    belonging to target_lab_id.

    Developer:
        Can access every lab.

    Lab user:
        Can access only their own lab.
        Global data (lab_id=None) can also be accessed
        when allow_global=True.
    """

    role = session.get("role")
    current_lab_id = session.get("lab_id")

    if role == "Developer":
        return True

    if target_lab_id == current_lab_id:
        return True

    if allow_global and target_lab_id is None:
        return True

    return False


@test_builder_bp.route("/configure-test/<int:test_id>")
def configure_test(test_id):

    if "lab_id" not in session:
        return redirect(url_for("login"))

    db = get_db()
    cursor = db.cursor(pymysql.cursors.DictCursor)

    try:

        cursor.execute("""
            SELECT
                id,
                test_name,
                lab_id
            FROM tests
            WHERE id=%s
              AND (
                  %s = 'Developer'
                  OR lab_id=%s
                  OR lab_id IS NULL
              )
        """, (
            test_id,
            session.get("role"),
            session["lab_id"]
        ))

        test = cursor.fetchone()

        if not test:

            flash(
                "Test not found or access denied.",
                "danger"
            )

            return redirect(
                url_for(
                    "test_builder.department_tests",
                    department_id=request.args.get(
                        "department_id",
                        1
                    )
                )
            )

        cursor.execute("""
            SELECT id
            FROM test_sections
            WHERE test_id=%s
            ORDER BY display_order,id
            LIMIT 1
        """, (test_id,))

        section = cursor.fetchone()

        if not section:

            flash(
                "No section found for this test.",
                "warning"
            )

            return redirect(
                url_for(
                    "test_builder.department_tests",
                    department_id=request.args.get(
                        "department_id",
                        1
                    )
                )
            )

        section_id = section["id"]

        return redirect(
            url_for(
                "test_builder.component_list",
                section_id=section_id
            )
        )

    finally:

        cursor.close()
        db.close()

    ############################################################
# ADD SECTION
############################################################

@test_builder_bp.route("/add-section/<int:test_id>", methods=["POST"])
def add_section(test_id):

    if "lab_id" not in session:
        return redirect(url_for("login"))

    db = get_db()
    cursor = db.cursor(pymysql.cursors.DictCursor)

    try:

        cursor.execute("""
            SELECT
                id,
                lab_id
            FROM tests
            WHERE id=%s
              AND (
                  %s = 'Developer'
                  OR lab_id=%s
              )
        """, (
            test_id,
            session.get("role"),
            session["lab_id"]
        ))

        test = cursor.fetchone()

        if not test:

            flash(
                "Test not found or access denied.",
                "danger"
            )

            return redirect(
                url_for("test_builder.configure_test_list")
            )

        cursor.execute("""
            INSERT INTO test_sections
            (
                test_id,
                lab_id,
                section_name,
                description,
                display_order
            )
            VALUES
            (
                %s,%s,%s,%s,%s
            )
        """, (
            test_id,
            test["lab_id"],
            request.form["section_name"],
            request.form.get("description"),
            request.form.get("display_order", 1)
        ))

        db.commit()

        flash(
            "Section added successfully.",
            "success"
        )

        return redirect(
            url_for(
                "test_builder.configure_single_test",
                test_id=test_id
            )
        )

    finally:

        cursor.close()
        db.close()
    ############################################################
# COMPONENT LIST
############################################################

@test_builder_bp.route("/components/<int:section_id>")
def component_list(section_id):

    if "lab_id" not in session:
        return redirect(url_for("login"))

    db = get_db()
    cursor = db.cursor(pymysql.cursors.DictCursor)

    try:

        cursor.execute("""
            SELECT
                ts.*,
                t.test_name,
                t.lab_id AS test_lab_id
            FROM test_sections ts
            JOIN tests t
                ON ts.test_id=t.id
            WHERE ts.id=%s
              AND (
                  %s = 'Developer'
                  OR t.lab_id=%s
                  OR t.lab_id IS NULL
              )
        """, (
            section_id,
            session.get("role"),
            session["lab_id"]
        ))

        section = cursor.fetchone()

        if not section:

            flash(
                "Section not found or access denied.",
                "danger"
            )

            return redirect(
                url_for(
                    "test_builder.configure_test_list"
                )
            )

        cursor.execute("""
            SELECT *
            FROM report_components
            WHERE section_id=%s
            ORDER BY display_order,id
        """, (section_id,))

        components = cursor.fetchall()

        return render_template(
            "test_builder/components.html",
            section=section,
            components=components
        )

    finally:

        cursor.close()
        db.close()
    ############################################################
# ADD COMPONENT
############################################################

############################################################
# ADD COMPONENT
############################################################
@test_builder_bp.route("/components/add/<int:section_id>", methods=["GET", "POST"])
def add_component(section_id):

    if "lab_id" not in session:
        return redirect(url_for("login"))

    db = get_db()
    cursor = db.cursor(pymysql.cursors.DictCursor)

    # -------------------------------------------------
    # Get Section Details
    # -------------------------------------------------
    cursor.execute("""
    SELECT
        ts.*,
        t.test_name,
        t.lab_id AS test_lab_id
    FROM test_sections ts
    JOIN tests t
        ON ts.test_id = t.id
    WHERE ts.id = %s
      AND (
          %s = 'Developer'
          OR t.lab_id = %s
          OR t.lab_id IS NULL
      )
""", (
    section_id,
    session.get("role"),
    session["lab_id"]
))

    section = cursor.fetchone()

    if not section:
        flash("Section not found.", "danger")
        cursor.close()
        db.close()
        return redirect(url_for("test_builder.configure_test_list"))

    # -------------------------------------------------
    # SAVE COMPONENT
    # -------------------------------------------------
    if request.method == "POST":

        component_name = request.form["component_name"].strip()
        component_type = request.form["component_type"].strip()
        display_order = request.form.get("display_order", 1)

        component_content = ""

        # ---------------------------------------------
        # Component Content
        # ---------------------------------------------

        if component_type == "heading":

            component_content = request.form.get(
                "heading_text",
                ""
            )

        elif component_type in ["paragraph", "interpretation"]:

            mode = request.form.get("mode", "static")

            if mode == "static":
                component_content = request.form.get(
                    "paragraph_text",
                    ""
                )

        elif component_type == "formula":

            component_content = request.form.get(
                "formula_text",
                ""
            )

        # ---------------------------------------------
        # CUSTOM TABLE
        # ---------------------------------------------

        elif component_type == "table":

            raw_table_config = request.form.get(
                "component_content",
                ""
            )

            try:

                if not raw_table_config:
                    raise ValueError("Table configuration is missing.")

                table_config = json.loads(raw_table_config)

                if not isinstance(table_config, dict):
                    raise ValueError("Invalid table configuration.")

                table_mode = table_config.get(
                    "table_mode",
                    "static"
                )

                if table_mode not in ["static", "dynamic"]:
                    raise ValueError("Invalid table mode.")

                headers = table_config.get("headers", [])
                rows = table_config.get("rows", [])

                if not isinstance(headers, list) or not headers:
                    raise ValueError("At least one column is required.")

                if not isinstance(rows, list) or not rows:
                    raise ValueError("At least one row is required.")

                if len(headers) > 20:
                    raise ValueError("Maximum 20 columns allowed.")

                if len(rows) > 50:
                    raise ValueError("Maximum 50 rows allowed.")

                if any(
                    not isinstance(header, str)
                    for header in headers
                ):
                    raise ValueError("Invalid column heading.")

                for row in rows:

                    if not isinstance(row, list):
                        raise ValueError("Invalid table row.")

                    if len(row) != len(headers):
                        raise ValueError(
                            "Table rows must have equal column counts."
                        )

                    if any(
                        not isinstance(value, str)
                        for value in row
                    ):
                        raise ValueError("Invalid table cell value.")

                # Normalize the configuration.
                table_config = {
                    "version": 1,
                    "table_mode": table_mode,
                    "title": str(
                        table_config.get("title", "")
                    ).strip(),
                    "headers": headers,
                    "rows": rows
                }

                component_content = json.dumps(
                    table_config,
                    ensure_ascii=False
                )

            except (ValueError, TypeError, json.JSONDecodeError) as e:

                flash(
                    f"Invalid table configuration: {str(e)}",
                    "danger"
                )

                cursor.close()
                db.close()

                return redirect(
                    url_for(
                        "test_builder.add_component",
                        section_id=section_id
                    )
                )


        elif component_type == "table":
            # Table layout is stored in component_content as JSON.
            # Static tables keep their configured cell values; dynamic tables
            # keep only the structure and are populated during Enter Results.
            try:
                table_config = json.loads(
                    request.form.get("table_config_json", "{}")
                )
            except (TypeError, json.JSONDecodeError):
                flash("Invalid table configuration. Please build the table again.", "danger")
                cursor.close()
                db.close()
                return redirect(url_for("test_builder.add_component", section_id=section_id))

            table_mode = str(table_config.get("table_mode", "dynamic")).lower()
            headers = table_config.get("headers")
            rows = table_config.get("rows")

            if table_mode not in ("static", "dynamic") or not isinstance(headers, list) or not isinstance(rows, list):
                flash("Please provide a valid table layout.", "danger")
                cursor.close()
                db.close()
                return redirect(url_for("test_builder.add_component", section_id=section_id))

            headers = [str(value).strip()[:100] for value in headers]
            rows = [str(value).strip()[:150] for value in rows]
            if not headers or not rows or len(headers) > 20 or len(rows) > 50 or any(not value for value in headers + rows):
                flash("A table needs 1–20 column headings and 1–50 row labels. Headings and labels cannot be blank.", "danger")
                cursor.close()
                db.close()
                return redirect(url_for("test_builder.add_component", section_id=section_id))

            table_config = {
                "table_mode": table_mode,
                "headers": headers,
                "rows": rows,
            }
            if table_mode == "static":
                cells = table_config.get("cells", [])
                if not isinstance(cells, list) or len(cells) != len(rows):
                    cells = [[""] * len(headers) for _ in rows]
                normalized_cells = []
                for row_index in range(len(rows)):
                    source_row = cells[row_index] if row_index < len(cells) and isinstance(cells[row_index], list) else []
                    normalized_cells.append([str(source_row[col_index])[:500] if col_index < len(source_row) else "" for col_index in range(len(headers))])
                table_config["cells"] = normalized_cells
            component_content = json.dumps(table_config, ensure_ascii=False)

        # ---------------------------------------------
        # Save Component
        # ---------------------------------------------

        cursor.execute("""
            INSERT INTO report_components
            (
                test_id,
                section_id,
                component_name,
                component_type,
                component_content,
                display_order,
                is_required,
                is_active
            )
            VALUES
            (
                %s,%s,%s,%s,%s,%s,1,1
            )
        """, (

            section["test_id"],
            section_id,
            component_name,
            component_type,
            component_content,
            display_order

        ))

        db.commit()

        component_id = cursor.lastrowid
        # ======================================================
# DICTIONARY RESULT
# ======================================================

        if component_type == "dictionary_result":

    # Create Dictionary
         cursor.execute("""
        INSERT INTO report_dictionaries
        (
            dictionary_name,
            description
        )
        VALUES
        (%s,%s)
    """, (

        component_name,
        "Auto Generated"

    ))

        dictionary_id = cursor.lastrowid

    # Save Dictionary Values
        values = request.form.getlist("dictionary_values[]")

        order = 1

        for value in values:

         value = value.strip()

         if value:

            cursor.execute("""
                INSERT INTO report_dictionary_values
                (
                    dictionary_id,
                    value_text,
                    display_order
                )
                VALUES
                (%s,%s,%s)
            """, (

                dictionary_id,
                value,
                order

            ))

            order += 1

    # Link Component -> Dictionary
        cursor.execute("""
        INSERT INTO report_component_settings
        (
            component_id,
            setting_key,
            setting_value
        )
        VALUES
        (%s,%s,%s)
    """, (

        component_id,
        "dictionary_id",
        str(dictionary_id)

    ))

        db.commit()

        # ======================================================
        # SAVE COMPONENT SETTINGS
        # ======================================================

        if component_type == "heading":

            cursor.execute("""
                INSERT INTO report_component_settings
                (
                    component_id,
                    setting_key,
                    setting_value
                )
                VALUES
                (%s,%s,%s)
            """, (

                component_id,
                "alignment",
                request.form.get(
                    "alignment",
                    "left"
                )

            ))

        elif component_type in ["paragraph", "interpretation"]:

            mode = request.form.get(
                "mode",
                "static"
            )

            cursor.execute("""
                INSERT INTO report_component_settings
                (
                    component_id,
                    setting_key,
                    setting_value
                )
                VALUES
                (%s,%s,%s)
            """, (

                component_id,
                "mode",
                mode

            ))

            if mode == "dictionary":

                dictionary_id = request.form.get("dictionary_id")

                if dictionary_id:

                    cursor.execute("""
                        INSERT INTO report_component_settings
                        (
                            component_id,
                            setting_key,
                            setting_value
                        )
                        VALUES
                        (%s,%s,%s)
                    """, (

                        component_id,
                        "dictionary_id",
                        dictionary_id

                    ))

        db.commit()

        cursor.close()
        db.close()

        # ---------------------------------------------
        # Redirect
        # ---------------------------------------------

        if component_type == "parameter_table":

            return redirect(
                url_for(
                    "test_builder.parameter_list",
                    component_id=component_id
                )
            )

        return redirect(
            url_for(
                "test_builder.component_list",
                section_id=section_id
            )
        )

    # -------------------------------------------------
    # GET PAGE
    # -------------------------------------------------

    cursor.execute("""
        SELECT
            id,
            dictionary_name
        FROM report_dictionaries
        ORDER BY dictionary_name
    """)

    dictionaries = cursor.fetchall()

    cursor.close()
    db.close()

    return render_template(
        "test_builder/add_component.html",
        section=section,
        dictionaries=dictionaries
    )
@test_builder_bp.route("/parameters/add/<int:component_id>", methods=["GET", "POST"])
def add_parameter(component_id):
    print("========== ADD_PARAMETER ROUTE CALLED ==========", flush=True)
    if "lab_id" not in session:
        return redirect(url_for("login"))

    db = get_db()
    cursor = db.cursor(pymysql.cursors.DictCursor)

    # -------------------------------------------------
    # Load Component Information
    # -------------------------------------------------

    cursor.execute("""
        SELECT
            rc.*,
            ts.section_name,
            t.test_name,
            t.lab_id AS test_lab_id
        FROM report_components rc
        JOIN test_sections ts
            ON rc.section_id = ts.id
        JOIN tests t
            ON rc.test_id = t.id
        WHERE rc.id = %s
          AND (
    %s = 'Developer'
    OR t.lab_id = %s
    OR t.lab_id IS NULL
)
    """, (
        component_id,
         session.get("role"),
         session["lab_id"]
    ))

    component = cursor.fetchone()

    if not component:
        flash("Component not found or access denied.", "danger")
        cursor.close()
        db.close()

        return redirect(
            url_for("test_builder.configure_test_list")
        )

    # -------------------------------------------------
    # SAVE PARAMETER
    # -------------------------------------------------

    if request.method == "POST":
        print("========== ADD_PARAMETER POST RECEIVED ==========", flush=True)
        print("FORM DATA:", request.form.to_dict(), flush=True)
        display_name = request.form["display_name"].strip()
        short_name = request.form.get("short_name")
        unit = request.form.get("unit")
        method = request.form.get("method")

        reference_type = request.form.get(
            "reference_type",
            "normal"
        )

        data_type = request.form.get(
            "data_type",
            "numeric"
        )

        display_order = request.form.get(
            "display_order",
            1
        )

        editable = 1 if request.form.get("editable") else 0
        optional_field = 1 if request.form.get("optional_field") else 0
        highlight_abnormal = (
            1 if request.form.get("highlight_abnormal") else 0
        )
        machine_readable = (
            1 if request.form.get("machine_readable") else 0
        )

        # ---------------------------------------------
        # Generate Parameter Code
        # ---------------------------------------------

        parameter_code = (
            display_name
            .upper()
            .replace(" ", "_")
            .replace("-", "_")
        )

                # ---------------------------------------------
        # Check Duplicate Parameter Within Same Component
        # ---------------------------------------------
        cursor.execute("""
            SELECT id
            FROM parameter_definition
            WHERE component_id = %s
              AND lab_id <=> %s
              AND parameter_code = %s
            LIMIT 1
        """, (
            component_id,
            component["test_lab_id"],
            parameter_code
        ))

        existing_parameter = cursor.fetchone()

        print(
            "DUPLICATE CHECK:",
            repr(existing_parameter),
            flush=True
        )

        if existing_parameter:
            flash(
                f"Parameter '{display_name}' already exists in this component.",
                "warning"
            )

            cursor.close()
            db.close()

            return redirect(
                url_for(
                    "test_builder.parameter_list",
                    component_id=component_id
                )
            )
        # ---------------------------------------------
        # Formula
        # ---------------------------------------------
        print(
    "REACHED FORMULA SECTION",
    flush=True
)
     
        # ---------------------------------------------
        # Formula
        # ---------------------------------------------
        formula_id = request.form.get("formula_id", "").strip()

        print("\n========== ADD PARAMETER DEBUG ==========", flush=True)
        print("Parameter name:", repr(display_name), flush=True)
        print("Data type:", repr(data_type), flush=True)
        print("Reference type:", repr(reference_type), flush=True)
        print("Submitted formula ID:", repr(formula_id), flush=True)

        if formula_id == "":
            formula_id = None
        else:
            try:
                formula_id = int(formula_id)
            except (ValueError, TypeError):
                flash("Invalid formula selected.", "danger")
                cursor.close()
                db.close()
                return redirect(
                    url_for(
                        "test_builder.add_parameter",
                        component_id=component_id
                    )
                )

        # Validate the selected formula exists and is active.
        if formula_id is not None:
            cursor.execute("""
                SELECT id
                FROM report_formulas
                WHERE id = %s
                  AND status = 'active'
                LIMIT 1
            """, (formula_id,))

            selected_formula = cursor.fetchone()

            if not selected_formula:
                flash(
                    "Selected formula does not exist or is inactive.",
                    "danger"
                )
                cursor.close()
                db.close()
                return redirect(
                    url_for(
                        "test_builder.add_parameter",
                        component_id=component_id
                    )
                )

        print("Formula ID to insert:", repr(formula_id), flush=True)
        print("=========================================\n", flush=True)



        # ---------------------------------------------
        # Insert Parameter
        # ---------------------------------------------

        cursor.execute("""
            INSERT INTO parameter_definition
            (
                component_id,
                lab_id,
                parameter_code,
                display_name,
                short_name,
                unit,
                method,
                formula_id,
                reference_type,
                data_type,
                editable,
                optional_field,
                highlight_abnormal,
                machine_readable,
                display_order
            )
            VALUES
            (
                %s, %s, %s, %s, %s,
                %s, %s, %s, %s, %s,
                %s, %s, %s, %s, %s
            )
        """, (
            component_id,
            component["test_lab_id"],
            parameter_code,
            display_name,
            short_name,
            unit,
            method,
            formula_id,
            reference_type,
            data_type,
            editable,
            optional_field,
            highlight_abnormal,
            machine_readable,
            display_order
        ))

        
        db.commit()
        parameter_id = cursor.lastrowid

        print(
            "INSERT SUCCESS:",
            "parameter_id =", parameter_id,
            "formula_id =", formula_id,
            flush=True
        )

        cursor.execute("""
            SELECT id, display_name, data_type, formula_id
            FROM parameter_definition
            WHERE id = %s
        """, (parameter_id,))

        saved_parameter = cursor.fetchone()

        print(
            "DATABASE VERIFICATION:",
            saved_parameter,
            flush=True
        )



        # ---------------------------------------------
        # Save Dropdown Values
        # ---------------------------------------------

        if reference_type == "list" or data_type == "list":

            options = request.form.getlist(
                "option_values[]"
            )

            order = 1

            for option in options:

                option = option.strip()

                if option:

                    cursor.execute("""
                        INSERT INTO parameter_dropdown_options
                        (
                            parameter_id,
                            option_value,
                            display_order
                        )
                        VALUES
                        (
                            %s, %s, %s
                        )
                    """, (
                        parameter_id,
                        option,
                        order
                    ))

                    order += 1

        db.commit()

        flash(
            "Parameter added successfully.",
            "success"
        )

        cursor.close()
        db.close()

        return redirect(
            url_for(
                "test_builder.parameter_list",
                component_id=component_id
            )
        )

    # -------------------------------------------------
    # SHOW FORM
    # -------------------------------------------------

    cursor.execute("""
        SELECT
            id,
            formula_name
        FROM report_formulas
        WHERE status = 'active'
        ORDER BY formula_name
    """)

    formulas = cursor.fetchall()

    cursor.close()
    db.close()

    return render_template(
        "test_builder/add_parameter.html",
        component=component,
        formulas=formulas
    )


############################################################
# PARAMETER LIST
############################################################

@test_builder_bp.route("/parameters/<int:component_id>")
def parameter_list(component_id):

    if "lab_id" not in session:
        return redirect(url_for("login"))

    db = get_db()
    cursor = db.cursor(pymysql.cursors.DictCursor)

    # -------------------------------------------------
    # Load Component Information
    # -------------------------------------------------

    cursor.execute("""
        SELECT
            rc.*,
            ts.section_name,
            t.test_name,
            t.lab_id AS test_lab_id
        FROM report_components rc
        JOIN test_sections ts
            ON rc.section_id = ts.id
        JOIN tests t
            ON rc.test_id = t.id
        WHERE rc.id = %s
          AND (
    %s = 'Developer'
    OR t.lab_id = %s
    OR t.lab_id IS NULL
)
    """, (
        component_id,
        session.get("role"),
        session["lab_id"]
    ))

    component = cursor.fetchone()

    if not component:

        flash(
            "Component not found or access denied.",
            "danger"
        )

        cursor.close()
        db.close()

        return redirect(
            url_for("test_builder.configure_test_list")
        )

    # -------------------------------------------------
    # Load Parameters
    # -------------------------------------------------

    cursor.execute("""
        SELECT *
        FROM parameter_definition
        WHERE component_id = %s
          AND lab_id <=> %s
        ORDER BY display_order, id
    """, (
        component_id,
        component["test_lab_id"]
    ))

    parameters = cursor.fetchall()

    cursor.close()
    db.close()

    return render_template(
        "test_builder/parameter_builder.html",
        component=component,
        parameters=parameters
    )
  


    ########################################################
# Reference Range List
########################################################

@test_builder_bp.route("/reference-ranges/<int:parameter_id>")
def reference_range_list(parameter_id):

    if "user_id" not in session:
        return redirect(url_for("login"))

    db = get_db()
    cursor = db.cursor(pymysql.cursors.DictCursor)

    # Parameter Details
    cursor.execute("""
    SELECT
        pd.*,
        rc.component_name,
        ts.section_name,
        t.test_name,
        t.lab_id AS test_lab_id
    FROM parameter_definition pd
    JOIN report_components rc
        ON pd.component_id = rc.id
    JOIN test_sections ts
        ON rc.section_id = ts.id
    JOIN tests t
        ON rc.test_id = t.id
    WHERE pd.id = %s
      AND (
          %s = 'Developer'
          OR t.lab_id = %s
          OR t.lab_id IS NULL
      )
""", (
    parameter_id,
    session.get("role"),
    session["lab_id"]
))

    parameter = cursor.fetchone()

    # Reference Ranges
    cursor.execute("""
        SELECT *
        FROM parameter_reference_ranges
        WHERE parameter_id=%s
        ORDER BY age_from
    """, (parameter_id,))

    ranges = cursor.fetchall()
    for r in ranges:
     print(r)
    for r in ranges:
     for field in [
        "lower_value",
        "upper_value",
        "critical_low",
        "critical_high"
    ]:
        if r[field] is not None:
            r[field] = format(r[field].normalize(), "f")
    cursor.close()
    db.close()

    return render_template(
        "test_builder/reference_ranges.html",
        parameter=parameter,
        ranges=ranges
    )
    
    ########################################################
# Add Reference Range
########################################################

@test_builder_bp.route(
    "/reference-ranges/add/<int:parameter_id>",
    methods=["GET", "POST"]
)
def add_reference_range(parameter_id):

    if "user_id" not in session:
        return redirect(url_for("login"))

    db = get_db()
    cursor = db.cursor(pymysql.cursors.DictCursor)

    try:
        # ==================================================
        # 1. GET PARAMETER DETAILS
        # ==================================================

        cursor.execute(
            """
            SELECT
                pd.*,
                rc.component_name,
                ts.section_name,
                t.test_name,
                t.id AS test_id,
                t.lab_id AS test_lab_id
            FROM parameter_definition pd
            JOIN report_components rc
                ON pd.component_id = rc.id
            JOIN test_sections ts
                ON rc.section_id = ts.id
            JOIN tests t
                ON rc.test_id = t.id
            WHERE pd.id = %s
              AND (
                  %s = 'Developer'
                  OR t.lab_id = %s
              )
            """,
            (
                parameter_id,
                session.get("role"),
                session.get("lab_id")
            )
        )

        parameter = cursor.fetchone()

        if not parameter:
            flash("Parameter not found.", "danger")
            return redirect(url_for("reports_management"))

        # ==================================================
        # 2. HANDLE FORM SUBMISSION
        # ==================================================

        if request.method == "POST":

            def decimal_or_none(value):
                value = (value or "").strip()

                if not value:
                    return None

                return Decimal(value)

            lower_value = decimal_or_none(
                request.form.get("lower_value")
            )

            upper_value = decimal_or_none(
                request.form.get("upper_value")
            )

            critical_low = decimal_or_none(
                request.form.get("critical_low")
            )

            critical_high = decimal_or_none(
                request.form.get("critical_high")
            )

            age_from = decimal_or_none(
                request.form.get("age_from")
            )

            age_to = decimal_or_none(
                request.form.get("age_to")
            )

            reference_text = (
                request.form.get("reference_text", "").strip()
                or None
            )

            interpretation = (
                request.form.get("interpretation", "").strip()
                or None
            )

            gender = request.form.get("gender", "").strip()
            age_unit = request.form.get("age_unit", "").strip()

            if not gender or not age_unit:
                flash(
                    "Please select both gender and age unit.",
                    "danger"
                )

                return render_template(
                    "test_builder/add_reference_range.html",
                    parameter=parameter
                )

            if (
                lower_value is not None
                and upper_value is not None
                and lower_value > upper_value
            ):
                flash(
                    "Lower reference value cannot exceed upper value.",
                    "danger"
                )

                return render_template(
                    "test_builder/add_reference_range.html",
                    parameter=parameter
                )

            if (
                age_from is not None
                and age_to is not None
                and age_from > age_to
            ):
                flash(
                    "Starting age cannot exceed ending age.",
                    "danger"
                )

                return render_template(
                    "test_builder/add_reference_range.html",
                    parameter=parameter
                )

            # ==============================================
            # 3. SAVE REFERENCE RANGE
            # ==============================================

            cursor.execute(
                """
                INSERT INTO parameter_reference_ranges
                (
                    parameter_id,
                    gender,
                    age_from,
                    age_to,
                    age_unit,
                    lower_value,
                    upper_value,
                    critical_low,
                    critical_high,
                    reference_text,
                    interpretation
                )
                VALUES
                (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    parameter_id,
                    gender,
                    age_from,
                    age_to,
                    age_unit,
                    lower_value,
                    upper_value,
                    critical_low,
                    critical_high,
                    reference_text,
                    interpretation
                )
            )

            db.commit()

            flash(
                "Reference range added successfully.",
                "success"
            )

            # Redirect using the existing parameter-specific endpoint.
            return redirect(
                url_for(
                    "test_builder.reference_range_list",
                    parameter_id=parameter_id
                )
            )

        # ==================================================
        # 4. DISPLAY ADD REFERENCE RANGE FORM
        # ==================================================

        return render_template(
            "test_builder/add_reference_range.html",
            parameter=parameter
        )

    except Exception as e:
        db.rollback()

        current_app.logger.exception(
            "Error adding reference range for parameter %s",
            parameter_id
        )

        flash(
            "Unable to process the reference range. Check the server logs.",
            "danger"
        )

        return redirect(
            url_for(
                "test_builder.reference_range_list",
                parameter_id=parameter_id
            )
        )

    finally:
        cursor.close()
        db.close()



@test_builder_bp.route("/departments")
def department_list():

   db = get_db()
   cursor = db.cursor(pymysql.cursors.DictCursor)

   cursor.execute("""
    SELECT
        d.id,
        d.department_name,
        d.department_code,
        COUNT(t.id) AS total_tests
    FROM departments d
    LEFT JOIN tests t
        ON t.department_id = d.id
    GROUP BY d.id, d.department_name, d.department_code
    ORDER BY d.department_name
""")

   departments = cursor.fetchall()

   print(departments)
   cursor.close()
   db.close()
    

   return render_template(
        "test_builder/departments.html",
        departments=departments
    )
@test_builder_bp.route("/department-tests/<int:department_id>")
def department_tests(department_id):

    if "lab_id" not in session:
        return redirect(url_for("login"))

    db = get_db()
    cursor = db.cursor(pymysql.cursors.DictCursor)

    try:
        role = session.get("role")
        lab_code = session.get("lab_id")
        numeric_lab_id = None

        # --------------------------------------------------
        # GET LOGGED-IN LABORATORY'S NUMERIC ID
        # --------------------------------------------------

        if role != "Developer":

            cursor.execute("""
                SELECT id
                FROM laboratories
                WHERE lab_id = %s
            """, (lab_code,))

            lab_row = cursor.fetchone()

            if not lab_row:
                flash("Laboratory not found.", "danger")
                return redirect(url_for("login"))

            numeric_lab_id = lab_row["id"]

        # --------------------------------------------------
        # GET DEPARTMENT
        # --------------------------------------------------

        cursor.execute("""
            SELECT *
            FROM departments
            WHERE id = %s
        """, (department_id,))

        department = cursor.fetchone()

        if not department:
            flash("Department not found.", "danger")
            return redirect(
                url_for("test_builder.department_list")
            )

        # --------------------------------------------------
        # FILTER VALUES
        # --------------------------------------------------

        creator_filter = request.args.get("creator", "all")
        lab_filter = request.args.get("lab_id", "all")
        status_filter = request.args.get("status", "all")

        # --------------------------------------------------
        # BASE QUERY
        #
        # display_price:
        #   Lab-specific override if available
        #   Otherwise the original master price
        #
        # Developer sees master price.
        # --------------------------------------------------

        query = """
            SELECT
                t.*,

                l.lab_name AS laboratory_name,

                CASE
                    WHEN t.lab_id IS NULL
                        THEN 'Developer'
                    ELSE 'Laboratory'
                END AS creator_type,

                CASE
                    WHEN %s = 'Developer'
                        THEN t.price
                    ELSE COALESCE(lto.price, t.price)
                END AS display_price

            FROM tests t

            LEFT JOIN laboratories l
                ON l.lab_id = t.lab_id

            LEFT JOIN lab_test_overrides lto
                ON lto.test_id = t.id
               AND lto.lab_id = %s
               AND t.lab_id IS NULL

            WHERE t.department_id = %s
        """

        params = [
            role,
            numeric_lab_id if numeric_lab_id is not None else 0,
            department_id
        ]

        # --------------------------------------------------
        # ACCESS CONTROL AND FILTERS
        # --------------------------------------------------

        if role == "Developer":

            if creator_filter == "developer":
                query += """
                    AND t.lab_id IS NULL
                """

            elif creator_filter == "laboratory":
                query += """
                    AND t.lab_id IS NOT NULL
                """

            if lab_filter != "all":
                query += """
                    AND t.lab_id = %s
                """
                params.append(lab_filter)

            if status_filter in ("Active", "Inactive"):
                query += """
                    AND t.status = %s
                """
                params.append(status_filter)

            # Laboratory options for Developer
            cursor.execute("""
                SELECT lab_id, lab_name
                FROM laboratories
                ORDER BY lab_name
            """)

            laboratories = cursor.fetchall()

        else:

            # Laboratory users see only their own tests
            # and Developer-created global tests.
            query += """
                AND (
                    t.lab_id = %s
                    OR t.lab_id IS NULL
                )
            """

            params.append(lab_code)

            laboratories = []

        # --------------------------------------------------
        # ORDER AND FETCH
        # --------------------------------------------------

        query += """
            ORDER BY t.test_name
        """

        cursor.execute(query, tuple(params))
        tests = cursor.fetchall()

        # --------------------------------------------------
        # RENDER
        # --------------------------------------------------

        return render_template(
            "test_builder/tests.html",
            department=department,
            tests=tests,
            laboratories=laboratories,
            creator_filter=creator_filter,
            lab_filter=lab_filter,
            status_filter=status_filter,
            role=role
        )

    finally:
        cursor.close()
        db.close()
    
@test_builder_bp.route("/toggle-test-status/<int:test_id>")
def toggle_test_status(test_id):

    if "lab_id" not in session:
        return redirect(url_for("login"))

    db = get_db()
    cursor = db.cursor(pymysql.cursors.DictCursor)

    try:
        cursor.execute("""
            SELECT id, status, lab_id
            FROM tests
            WHERE id = %s
              AND (
                  %s = 'Developer'
                  OR lab_id = %s
              )
        """, (
            test_id,
            session.get("role"),
            session["lab_id"]
        ))

        test = cursor.fetchone()

        if not test:
            flash(
                "Global tests can only be managed by Developer, "
                "or test not found.",
                "danger"
            )
            return redirect(
                request.referrer
                or url_for("test_builder.configure_test_list")
            )

        new_status = (
            "Inactive"
            if test["status"] == "Active"
            else "Active"
        )

        cursor.execute("""
            UPDATE tests
            SET status = %s
            WHERE id = %s
              AND (
                  %s = 'Developer'
                  OR lab_id = %s
              )
        """, (
            new_status,
            test_id,
            session.get("role"),
            session["lab_id"]
        ))

        db.commit()

        flash("Test status updated.", "success")

        return redirect(
            request.referrer
            or url_for("test_builder.configure_test_list")
        )

    except Exception:
        db.rollback()
        raise

    finally:
        cursor.close()
        db.close()


@test_builder_bp.route(
    "/edit-test/<int:test_id>",
    methods=["GET", "POST"]
)
@test_builder_bp.route(
    "/edit-test/<int:test_id>",
    methods=["GET", "POST"]
)
def edit_test(test_id):

    # ======================================================
    # STEP 1: AUTHENTICATION
    # ======================================================

    user_role = session.get("role")
    lab_code = session.get("lab_id")

    if not user_role:
        return redirect(url_for("login"))

    is_developer = user_role == "Developer"

    # Developer does not require lab_id.
    if not is_developer and not lab_code:
        return redirect(url_for("login"))

    db = get_db()
    cursor = db.cursor(pymysql.cursors.DictCursor)

    try:

        # ==================================================
        # STEP 2: GET NUMERIC LAB ID
        # ==================================================

        numeric_lab_id = None

        if not is_developer:

            cursor.execute("""
                SELECT id, lab_id
                FROM laboratories
                WHERE lab_id = %s
                LIMIT 1
            """, (lab_code,))

            lab_row = cursor.fetchone()

            if not lab_row:

                flash(
                    "Laboratory not found. Please log in again.",
                    "danger"
                )

                return redirect(url_for("login"))

            numeric_lab_id = lab_row["id"]

        # ==================================================
        # STEP 3: FETCH TEST WITH ACCESS CONTROL
        # ==================================================

        cursor.execute("""
            SELECT *
            FROM tests
            WHERE id = %s
              AND (
                    %s = 'Developer'
                    OR lab_id = %s
                    OR lab_id IS NULL
              )
            LIMIT 1
        """, (
            test_id,
            user_role,
            lab_code
        ))

        test = cursor.fetchone()

        if not test:

            flash(
                "Test not found or access denied.",
                "danger"
            )

            return redirect(
                url_for("test_builder.department_list")
            )

        # ==================================================
        # STEP 4: DETERMINE EDIT PERMISSIONS
        # ==================================================

        is_global = test.get("lab_id") is None

        # Laboratory users can only change the price
        # of Developer-created global tests.

        price_only_mode = (
            not is_developer
            and is_global
        )

        # ==================================================
        # STEP 5: LABORATORY PRICE OVERRIDE
        # ==================================================

        if price_only_mode:

            cursor.execute("""
                CREATE TABLE IF NOT EXISTS lab_test_overrides (

                    id BIGINT AUTO_INCREMENT PRIMARY KEY,

                    lab_id BIGINT NOT NULL,

                    test_id BIGINT NOT NULL,

                    price DECIMAL(12,2) NOT NULL,

                    updated_at TIMESTAMP
                        DEFAULT CURRENT_TIMESTAMP
                        ON UPDATE CURRENT_TIMESTAMP,

                    UNIQUE KEY uq_lab_test_override
                        (lab_id, test_id),

                    INDEX idx_lab_test_override_test
                        (test_id)

                )
            """)

            # Fetch existing laboratory price.

            cursor.execute("""
                SELECT price
                FROM lab_test_overrides
                WHERE lab_id = %s
                  AND test_id = %s
                LIMIT 1
            """, (
                numeric_lab_id,
                test_id
            ))

            override = cursor.fetchone()

            # Preserve original Developer price.

            test["master_price"] = test["price"]

            if override:

                test["price"] = override["price"]

        # ==================================================
        # STEP 6: FETCH DEPARTMENT
        # ==================================================

        cursor.execute("""
            SELECT *
            FROM departments
            WHERE id = %s
            LIMIT 1
        """, (test["department_id"],))

        department = cursor.fetchone()

        if not department:

            flash(
                "Department information not found.",
                "danger"
            )

            return redirect(
                url_for("test_builder.department_list")
            )

        # ==================================================
        # STEP 7: HANDLE FORM SUBMISSION
        # ==================================================

        if request.method == "POST":

            # ==============================================
            # CASE A: LABORATORY EDITING GLOBAL TEST PRICE
            # ==============================================

            if price_only_mode:

                raw_price = (
                    request.form.get("price") or ""
                ).strip()

                try:

                    price = Decimal(raw_price)

                    if (
                        not price.is_finite()
                        or price < 0
                    ):
                        raise ValueError("Invalid price")

                except Exception:

                    flash(
                        "Enter a valid non-negative price.",
                        "danger"
                    )

                    return render_template(
                        "test_builder/test_form.html",
                        test=test,
                        department=department,
                        test_code=test["test_code"],
                        edit_mode=True,
                        price_only_mode=True
                    )

                # Save laboratory-specific price.
                # Never modify the global test price.

                cursor.execute("""
                    INSERT INTO lab_test_overrides
                        (lab_id, test_id, price)

                    VALUES (%s, %s, %s)

                    ON DUPLICATE KEY UPDATE
                        price = VALUES(price)

                """, (
                    numeric_lab_id,
                    test_id,
                    price
                ))

                db.commit()

                flash(
                    "Your laboratory's price was saved. "
                    "The global test was not changed.",
                    "success"
                )

            # ==============================================
            # CASE B: DEVELOPER OR LAB-OWNED TEST
            # ==============================================

            else:

                test_name = (
                    request.form.get("test_name") or ""
                ).strip()

                short_name = (
                    request.form.get("short_name") or ""
                ).strip()

                sample_type = (
                    request.form.get("sample_type") or ""
                ).strip()

                report_time = (
                    request.form.get("report_time") or ""
                ).strip()

                description = (
                    request.form.get("description") or ""
                ).strip()

                raw_price = (
                    request.form.get("price") or ""
                ).strip()

                # ------------------------------------------
                # VALIDATION
                # ------------------------------------------

                if not test_name or not short_name:

                    flash(
                        "Test name and short name are required.",
                        "danger"
                    )

                    return render_template(
                        "test_builder/test_form.html",
                        test=test,
                        department=department,
                        test_code=test["test_code"],
                        edit_mode=True,
                        price_only_mode=False
                    )

                try:

                    price = Decimal(raw_price)

                    if (
                        not price.is_finite()
                        or price < 0
                    ):
                        raise ValueError("Invalid price")

                except Exception:

                    flash(
                        "Enter a valid non-negative price.",
                        "danger"
                    )

                    return render_template(
                        "test_builder/test_form.html",
                        test=test,
                        department=department,
                        test_code=test["test_code"],
                        edit_mode=True,
                        price_only_mode=False
                    )

                # ------------------------------------------
                # UPDATE TEST
                # ------------------------------------------

                cursor.execute("""
                    UPDATE tests

                    SET
                        test_name = %s,
                        short_name = %s,
                        price = %s,
                        sample_type = %s,
                        report_time = %s,
                        description = %s

                    WHERE id = %s

                      AND (
                            %s = 'Developer'
                            OR lab_id = %s
                      )

                """, (
                    test_name,
                    short_name,
                    price,
                    sample_type,
                    report_time,
                    description,
                    test_id,
                    user_role,
                    lab_code
                ))

                # The initial SELECT already verified access.
                # Do not treat rowcount=0 as an authorization
                # failure: MySQL returns zero if values
                # were submitted without any actual changes.

                db.commit()

                flash(
                    "Test updated successfully.",
                    "success"
                )

            # ==============================================
            # STEP 8: REDIRECT AFTER SUCCESS
            # ==============================================

            return redirect(
                url_for(
                    "test_builder.department_tests",
                    department_id=test["department_id"]
                )
            )

        # ==================================================
        # STEP 9: DISPLAY EDIT FORM
        # ==================================================

        return render_template(
            "test_builder/test_form.html",
            test=test,
            department=department,
            test_code=test["test_code"],
            edit_mode=True,
            price_only_mode=price_only_mode
        )

    except Exception:

        db.rollback()

        current_app.logger.exception(
            "Error editing test | Test ID=%s",
            test_id
        )

        raise

    finally:

        cursor.close()
        db.close()

        
@test_builder_bp.route(
    "/components/edit/<int:component_id>",
    methods=["GET", "POST"]
)
def edit_component(component_id):

    if "lab_id" not in session:
        return redirect(url_for("login"))

    db = get_db()
    cursor = db.cursor(pymysql.cursors.DictCursor)

    try:

        # -----------------------------------------
        # LOAD COMPONENT AND VALIDATE ACCESS
        # -----------------------------------------

        cursor.execute("""
            SELECT
                rc.*,
                t.lab_id AS test_lab_id
            FROM report_components rc
            JOIN tests t
                ON rc.test_id = t.id
            WHERE rc.id = %s
              AND (
                  %s = 'Developer'
                  OR t.lab_id = %s
              )
        """, (
            component_id,
            session.get("role"),
            session["lab_id"]
        ))

        component = cursor.fetchone()

        if not component:
            flash("Component not found.", "danger")
            return redirect(
                url_for("test_builder.configure_test_list")
            )

        component_type = component["component_type"].lower()

        # -----------------------------------------
        # LOAD EXISTING COMPONENT SETTINGS
        # -----------------------------------------

        cursor.execute("""
            SELECT setting_key, setting_value
            FROM report_component_settings
            WHERE component_id = %s
        """, (component_id,))

        settings_rows = cursor.fetchall()

        component_settings = {
            row["setting_key"]: row["setting_value"]
            for row in settings_rows
        }

        # -----------------------------------------
        # LOAD DICTIONARIES
        # -----------------------------------------

        cursor.execute("""
            SELECT id, dictionary_name
            FROM report_dictionaries
            ORDER BY dictionary_name
        """)

        dictionaries = cursor.fetchall()

        # -----------------------------------------
        # HANDLE UPDATE
        # -----------------------------------------

        if request.method == "POST":

            component_name = request.form.get(
                "component_name", ""
            ).strip()

            display_order = request.form.get(
                "display_order", 1
            )

            if not component_name:
                flash("Component name is required.", "danger")
                return redirect(request.url)

            try:
                display_order = int(display_order)

                if display_order < 1:
                    raise ValueError

            except (ValueError, TypeError):
                flash("Invalid display order.", "danger")
                return redirect(request.url)

            component_content = component.get(
                "component_content", ""
            )

            # -------------------------------------
            # HEADING
            # -------------------------------------

            if component_type == "heading":

                component_content = request.form.get(
                    "heading_text", ""
                ).strip()

                alignment = request.form.get(
                    "alignment", "left"
                )

                if alignment not in ["left", "center", "right"]:
                    alignment = "left"

            # -------------------------------------
            # PARAGRAPH / INTERPRETATION
            # -------------------------------------

            elif component_type in ["paragraph", "interpretation"]:

                mode = request.form.get(
                    "mode", "static"
                )

                if mode not in ["static", "dictionary"]:
                    flash("Invalid content mode.", "danger")
                    return redirect(request.url)

                if mode == "static":

                    component_content = request.form.get(
                        "paragraph_text", ""
                    ).strip()

                else:

                    dictionary_id = request.form.get(
                        "dictionary_id", ""
                    ).strip()

                    if not dictionary_id.isdigit():
                        flash("Please select a valid dictionary.", "danger")
                        return redirect(request.url)

                    cursor.execute("""
                        SELECT id
                        FROM report_dictionaries
                        WHERE id = %s
                    """, (int(dictionary_id),))

                    if not cursor.fetchone():
                        flash("Selected dictionary was not found.", "danger")
                        return redirect(request.url)

                    component_content = ""

            # -------------------------------------
            # UPDATE COMPONENT
            # -------------------------------------

            cursor.execute("""
                UPDATE report_components
                SET
                    component_name = %s,
                    component_content = %s,
                    display_order = %s
                WHERE id = %s
            """, (
                component_name,
                component_content,
                display_order,
                component_id
            ))

            # -------------------------------------
            # SAVE SETTINGS HELPER
            # -------------------------------------

            def save_component_setting(key, value):

                cursor.execute("""
                    SELECT component_id
                    FROM report_component_settings
                    WHERE component_id = %s
                      AND setting_key = %s
                    LIMIT 1
                """, (component_id, key))

                existing = cursor.fetchone()

                if existing:

                    cursor.execute("""
                        UPDATE report_component_settings
                        SET setting_value = %s
                        WHERE component_id = %s
                          AND setting_key = %s
                    """, (str(value), component_id, key))

                else:

                    cursor.execute("""
                        INSERT INTO report_component_settings
                        (
                            component_id,
                            setting_key,
                            setting_value
                        )
                        VALUES (%s, %s, %s)
                    """, (component_id, key, str(value)))

            # -------------------------------------
            # SAVE HEADING ALIGNMENT
            # -------------------------------------

            if component_type == "heading":

                save_component_setting(
                    "alignment",
                    alignment
                )

            # -------------------------------------
            # SAVE PARAGRAPH SETTINGS
            # -------------------------------------

            elif component_type in ["paragraph", "interpretation"]:

                save_component_setting(
                    "mode",
                    mode
                )

                if mode == "dictionary":

                    save_component_setting(
                        "dictionary_id",
                        dictionary_id
                    )

                else:

                    cursor.execute("""
                        DELETE FROM report_component_settings
                        WHERE component_id = %s
                          AND setting_key = 'dictionary_id'
                    """, (component_id,))

            db.commit()

            flash(
                "Component updated successfully.",
                "success"
            )

            return redirect(
                url_for(
                    "test_builder.component_list",
                    section_id=component["section_id"]
                )
            )

        # -----------------------------------------
        # RENDER EDIT PAGE
        # -----------------------------------------

        return render_template(
            "test_builder/edit_component.html",
            component=component,
            component_settings=component_settings,
            dictionaries=dictionaries
        )

    except Exception:

        db.rollback()
        current_app.logger.exception(
            "Component edit failed | component_id=%s",
            component_id
        )

        flash("Component update failed.", "danger")

        return redirect(
            url_for(
                "test_builder.component_list",
                section_id=component["section_id"]
            ) if 'component' in locals() and component
            else url_for("test_builder.configure_test_list")
        )

    finally:

        cursor.close()
        db.close()        
########################################################
# Edit Reference Range
########################################################

@test_builder_bp.route(
    "/reference-ranges/edit/<int:range_id>",
    methods=["GET", "POST"]
)
def edit_reference_range(range_id):

    if "user_id" not in session:
        return redirect(url_for("login"))

    db = get_db()
    cursor = db.cursor(pymysql.cursors.DictCursor)

    # --------------------------------------------------
    # Get Existing Reference Range
    # --------------------------------------------------

    cursor.execute("""
        SELECT *
        FROM parameter_reference_ranges
        WHERE id = %s
    """, (range_id,))

    reference = cursor.fetchone()

    if not reference:

        flash(
            "Reference range not found.",
            "danger"
        )

        cursor.close()
        db.close()

        return redirect(
            url_for(
                "test_builder.configure_test_list"
            )
        )

    parameter_id = reference["parameter_id"]

    # --------------------------------------------------
    # Get Parameter Details
    # --------------------------------------------------

    cursor.execute("""
        SELECT
            pd.*,
            rc.component_name,
            ts.section_name,
            t.test_name,
            t.lab_id AS test_lab_id

        FROM parameter_definition pd

        JOIN report_components rc
            ON pd.component_id = rc.id

        JOIN test_sections ts
            ON rc.section_id = ts.id

        JOIN tests t
            ON rc.test_id = t.id

        WHERE pd.id = %s
          AND (
                %s = 'Developer'
                OR t.lab_id = %s
                OR t.lab_id IS NULL
          )
    """, (
        parameter_id,
        session.get("role", ""),
        session.get("lab_id")
    ))

    # IMPORTANT:
    # Fetch ONLY ONCE
    parameter = cursor.fetchone()

    if not parameter:

        flash(
            "Parameter not found or access denied.",
            "danger"
        )

        cursor.close()
        db.close()

        return redirect(
            url_for(
                "test_builder.configure_test_list"
            )
        )

    # --------------------------------------------------
    # Save Changes
    # --------------------------------------------------

    if request.method == "POST":

        def decimal_or_none(value):

            value = (value or "").strip()

            return Decimal(value) if value else None

        lower_value = decimal_or_none(
            request.form.get("lower_value")
        )

        upper_value = decimal_or_none(
            request.form.get("upper_value")
        )

        critical_low = decimal_or_none(
            request.form.get("critical_low")
        )

        critical_high = decimal_or_none(
            request.form.get("critical_high")
        )

        age_from = decimal_or_none(
            request.form.get("age_from")
        )

        age_to = decimal_or_none(
            request.form.get("age_to")
        )

        reference_text = (
            request.form.get(
                "reference_text",
                ""
            ).strip()
            or None
        )

        interpretation = (
            request.form.get(
                "interpretation",
                ""
            ).strip()
            or None
        )

        cursor.execute("""
            UPDATE parameter_reference_ranges
            SET
                gender = %s,
                age_from = %s,
                age_to = %s,
                age_unit = %s,
                lower_value = %s,
                upper_value = %s,
                critical_low = %s,
                critical_high = %s,
                reference_text = %s,
                interpretation = %s

            WHERE id = %s
        """, (
            request.form["gender"],
            age_from,
            age_to,
            request.form["age_unit"],
            lower_value,
            upper_value,
            critical_low,
            critical_high,
            reference_text,
            interpretation,
            range_id
        ))

        db.commit()

        flash(
            "Reference Range updated successfully.",
            "success"
        )

        cursor.close()
        db.close()

        return redirect(
            url_for(
                "test_builder.reference_range_list",
                parameter_id=parameter_id
            )
        )

    # --------------------------------------------------
    # Show Edit Page
    # --------------------------------------------------

    cursor.close()
    db.close()

    return render_template(
        "test_builder/add_reference_range.html",
        parameter=parameter,
        reference=reference,
        edit_mode=True
    )
########################################################
# Delete Reference Range
########################################################

@test_builder_bp.route("/reference-ranges/delete/<int:range_id>")
def delete_reference_range(range_id):

    if "user_id" not in session:
        return redirect(url_for("login"))

    db = get_db()
    cursor = db.cursor(pymysql.cursors.DictCursor)

    # Get parameter id before deleting
    cursor.execute("""
    SELECT
        prr.parameter_id,
        pd.lab_id,
        t.lab_id AS test_lab_id
    FROM parameter_reference_ranges prr
    JOIN parameter_definition pd
        ON prr.parameter_id=pd.id
    JOIN report_components rc
        ON pd.component_id=rc.id
    JOIN tests t
        ON rc.test_id=t.id
    WHERE prr.id=%s
      AND (
          %s = 'Developer'
          OR t.lab_id=%s
      )
""", (
    range_id,
    session.get("role"),
    session["lab_id"]
))

    reference = cursor.fetchone()

    if not reference:
     flash(
        "Reference range not found or access denied.",
        "danger"
    )
     cursor.close()
     db.close()
     return redirect(
        url_for(
            "test_builder.configure_test_list"
        )
    )

    parameter_id = reference["parameter_id"]
    cursor.execute("""
    SELECT pd.lab_id
    FROM parameter_definition pd
    WHERE pd.id = %s
""", (parameter_id,))

    parameter = cursor.fetchone()

    if not parameter:
     flash("Parameter not found.", "danger")
     cursor.close()
     db.close()
     return redirect(url_for("test_builder.configure_test_list"))

    if (
     session.get("role") != "Developer"
     and parameter["lab_id"] != session["lab_id"]
):
     flash("Access denied.", "danger")
     cursor.close()
     db.close()
     return redirect(url_for("test_builder.configure_test_list"))

    # Delete reference range
    cursor.execute("""
        DELETE FROM parameter_reference_ranges
        WHERE id=%s
    """, (range_id,))

    db.commit()

    cursor.close()
    db.close()

    flash("Reference Range deleted successfully.", "success")

    return redirect(
        url_for(
            "test_builder.reference_range_list",
            parameter_id=parameter_id
        )
    )  
@test_builder_bp.route(
    "/parameters/dropdown-options/<int:parameter_id>",
    methods=["POST"]
)
def save_dropdown_options(parameter_id):

    if "lab_id" not in session:
        return redirect(url_for("login"))

    db = get_db()
    cursor = db.cursor(pymysql.cursors.DictCursor)

    try:

        cursor.execute("""
            SELECT
                pd.id
            FROM parameter_definition pd
            JOIN report_components rc
                ON pd.component_id=rc.id
            JOIN tests t
                ON rc.test_id=t.id
            WHERE pd.id=%s
              AND (
                  %s = 'Developer'
                  OR t.lab_id=%s
              )
        """, (
            parameter_id,
            session.get("role"),
            session["lab_id"]
        ))

        parameter = cursor.fetchone()

        if not parameter:

            flash(
                "Parameter not found or access denied.",
                "danger"
            )

            return redirect(
                url_for(
                    "test_builder.configure_test_list"
                )
            )

        options = request.form.getlist(
            "option_values[]"
        )

        cursor.execute("""
            DELETE FROM parameter_dropdown_options
            WHERE parameter_id=%s
        """, (parameter_id,))

        for val in options:

            val = val.strip()

            if val:

                cursor.execute("""
                    INSERT INTO parameter_dropdown_options
                    (
                        parameter_id,
                        option_value
                    )
                    VALUES
                    (%s,%s)
                """, (
                    parameter_id,
                    val
                ))

        db.commit()

        flash(
            "Dictionary options updated successfully.",
            "success"
        )

        return redirect(request.referrer)

    finally:

        cursor.close()
        db.close() 
@test_builder_bp.route("/report-dictionaries")
def report_dictionaries():

    if "lab_id" not in session:
        return redirect(url_for("login"))

    db = get_db()
    cursor = db.cursor(pymysql.cursors.DictCursor)

    cursor.execute("""
        SELECT
            rd.id,
            rd.dictionary_name,
            rd.description,
            COUNT(rdv.id) AS total_values
        FROM report_dictionaries rd
        LEFT JOIN report_dictionary_values rdv
            ON rd.id = rdv.dictionary_id
        GROUP BY
            rd.id,
            rd.dictionary_name,
            rd.description
        ORDER BY
            rd.dictionary_name
    """)

    dictionaries = cursor.fetchall()

    cursor.close()
    db.close()

    return render_template(
        "test_builder/report_dictionaries.html",
        dictionaries=dictionaries
    )
@test_builder_bp.route("/report-dictionaries/add", methods=["GET","POST"])
def add_report_dictionary():

    if "lab_id" not in session:
        return redirect(url_for("login"))

    db = get_db()
    cursor = db.cursor()

    if request.method == "POST":

        dictionary_name = request.form["dictionary_name"]
        description = request.form.get("description","")

        cursor.execute("""
            INSERT INTO report_dictionaries
            (
                dictionary_name,
                description
            )
            VALUES
            (%s,%s)
        """,(dictionary_name,description))

        db.commit()

        cursor.close()
        db.close()

        flash("Dictionary Added Successfully","success")

        return redirect(
            url_for("test_builder.report_dictionaries")
        )

    cursor.close()
    db.close()

    return render_template(
        "test_builder/add_report_dictionary.html"
    )
@test_builder_bp.route("/report-dictionaries/<int:dictionary_id>", methods=["GET","POST"])
def manage_dictionary(dictionary_id):

    if "lab_id" not in session:
        return redirect(url_for("login"))

    db = get_db()
    cursor = db.cursor(pymysql.cursors.DictCursor)

    cursor.execute("""
        SELECT *
        FROM report_dictionaries
        WHERE id=%s
    """,(dictionary_id,))

    dictionary = cursor.fetchone()

    if request.method=="POST":

        value = request.form["value_text"]

        cursor.execute("""
            INSERT INTO report_dictionary_values
            (
                dictionary_id,
                value_text,
                display_order
            )
            VALUES
            (%s,%s,1)
        """,(dictionary_id,value))

        db.commit()

        return redirect(
            url_for(
                "test_builder.manage_dictionary",
                dictionary_id=dictionary_id
            )
        )

    cursor.execute("""
        SELECT *
        FROM report_dictionary_values
        WHERE dictionary_id=%s
        ORDER BY
            display_order,
            id
    """,(dictionary_id,))

    values = cursor.fetchall()

    cursor.close()
    db.close()

    return render_template(
        "test_builder/manage_dictionary.html",
        dictionary=dictionary,
        values=values
    )
@test_builder_bp.route("/report-formulas")
def report_formulas():

    if "lab_id" not in session:
        return redirect(url_for("login"))

    db = get_db()
    cursor = db.cursor(pymysql.cursors.DictCursor)

    cursor.execute("""
        SELECT *
        FROM report_formulas
        ORDER BY formula_name
    """)

    formulas = cursor.fetchall()

    cursor.close()
    db.close()

    return render_template(
    "formulas/formula_list.html",
    formulas=formulas
)
@test_builder_bp.route("/report-formulas/add", methods=["GET", "POST"])
def add_formula():

    if "lab_id" not in session:
        return redirect(url_for("login"))

    db = get_db()
    cursor = db.cursor(pymysql.cursors.DictCursor)

    if request.method == "POST":

        formula_name = request.form["formula_name"].strip()

        formula_expression = request.form["formula_expression"].strip()

        description = request.form.get("description", "").strip()

        category = request.form.get("category", "").strip()

        status = request.form.get("status", "active")

        cursor.execute("""
            INSERT INTO report_formulas
            (
                formula_name,
                formula_expression,
                description,
                category,
                status
            )
            VALUES
            (
                %s, %s, %s, %s, %s
            )
        """, (

            formula_name,
            formula_expression,
            description,
            category,
            status

        ))

        db.commit()

        flash(
            "Formula added successfully.",
            "success"
        )

        cursor.close()
        db.close()

        return redirect(
            url_for("test_builder.report_formulas")
        )

    cursor.close()
    db.close()

    return render_template(
        "formulas/add_formula.html"
    )
@test_builder_bp.route("/report-formulas/edit/<int:formula_id>", methods=["GET", "POST"])
def edit_formula(formula_id):

    if "lab_id" not in session:
        return redirect(url_for("login"))

    db = get_db()
    cursor = db.cursor(pymysql.cursors.DictCursor)

    # -------------------------------
    # Get Formula
    # -------------------------------

    cursor.execute("""
        SELECT *
        FROM report_formulas
        WHERE id = %s
    """, (formula_id,))

    formula = cursor.fetchone()

    if not formula:

        flash("Formula not found.", "danger")

        cursor.close()
        db.close()

        return redirect(
            url_for("test_builder.report_formulas")
        )

    # -------------------------------
    # Update Formula
    # -------------------------------

    if request.method == "POST":

        formula_name = request.form["formula_name"].strip()

        formula_expression = request.form["formula_expression"].strip()

        description = request.form.get("description", "").strip()

        category = request.form.get("category", "").strip()

        status = request.form.get("status", "active")

        cursor.execute("""
            UPDATE report_formulas
            SET
                formula_name=%s,
                formula_expression=%s,
                description=%s,
                category=%s,
                status=%s
            WHERE id=%s
        """, (

            formula_name,
            formula_expression,
            description,
            category,
            status,
            formula_id

        ))

        db.commit()

        flash(
            "Formula updated successfully.",
            "success"
        )

        cursor.close()
        db.close()

        return redirect(
            url_for("test_builder.report_formulas")
        )

    cursor.close()
    db.close()

    return render_template(
        "formulas/edit_formula.html",
        formula=formula
    )
@test_builder_bp.route("/formula-master/delete/<int:formula_id>")
def delete_formula(formula_id):

    if "lab_id" not in session:
        return redirect(url_for("login"))

    db = get_db()
    cursor = db.cursor()

    cursor.execute("""
        DELETE
        FROM report_formulas
        WHERE id=%s
    """,(formula_id,))

    db.commit()

    cursor.close()
    db.close()

    flash("Formula Deleted","success")

    return redirect(
        url_for("test_builder.report_formulas")
    )
@test_builder_bp.route("/configure-parameter/<int:parameter_id>")
def configure_parameter(parameter_id):

    if "lab_id" not in session:
        return redirect(url_for("login"))

    db = get_db()
    cursor = db.cursor(pymysql.cursors.DictCursor)

    cursor.execute("""
    SELECT
        pd.*
    FROM parameter_definition pd
    JOIN report_components rc
        ON pd.component_id=rc.id
    JOIN tests t
        ON rc.test_id=t.id
    WHERE pd.id=%s
      AND (
          %s = 'Developer'
          OR t.lab_id=%s
          OR t.lab_id IS NULL
      )
      AND pd.lab_id <=> t.lab_id
""", (
    parameter_id,
    session.get("role"),
    session["lab_id"]
))

    parameter = cursor.fetchone()

    if not parameter:
        flash("Parameter not found.", "danger")
        cursor.close()
        db.close()
        return redirect(request.referrer)

    cursor.close()
    db.close()

    return render_template(
        "test_builder/configure_parameter.html",
        parameter=parameter
    )
@test_builder_bp.route('/delete-component/<int:component_id>', methods=['POST'])

def delete_component(component_id):

    db = get_db()
    cursor = db.cursor(pymysql.cursors.DictCursor)

    if "lab_id" not in session:
     return redirect(url_for("login"))

    cursor.execute("""
    SELECT
        rc.*,
        t.lab_id AS test_lab_id
    FROM report_components rc
    JOIN tests t
        ON rc.test_id=t.id
    WHERE rc.id=%s
      AND (
          %s = 'Developer'
          OR t.lab_id=%s
      )
""", (
    component_id,
    session.get("role"),
    session["lab_id"]
))

    component = cursor.fetchone()

    if not component:
     flash(
        "Component not found or access denied.",
        "danger"
    )
     cursor.close()
     db.close()
     return redirect(request.referrer)

    # If parameter component, delete all parameters first
    if component["component_type"].lower() in ["parameter", "parameter table"]:

        cursor.execute("""
            DELETE FROM parameter_definition
            WHERE component_id=%s
        """, (component_id,))

    # Finally delete component
    cursor.execute("""
        DELETE FROM report_components
        WHERE id=%s
    """, (component_id,))

    db.commit()

    flash("Component deleted successfully.", "success")

    return redirect(
        url_for(
            "test_builder.configure_test",
            test_id=component["test_id"]
        )
    )
@test_builder_bp.route(
    "/edit-dictionary-result/<int:component_id>",
    methods=["GET", "POST"]
)
def edit_dictionary_result(component_id):

    # ==========================================================
    # 1. CHECK LOGIN
    # ==========================================================

    if "lab_id" not in session:
        return redirect(url_for("login"))

    db = None
    cursor = None

    try:
        db = get_db()
        cursor = db.cursor(pymysql.cursors.DictCursor)

        # ======================================================
        # 2. LOAD COMPONENT AND VALIDATE ACCESS
        # ======================================================

        cursor.execute(
            """
            SELECT
                rc.*,
                t.lab_id AS test_lab_id
            FROM report_components rc
            JOIN tests t
                ON rc.test_id = t.id
            WHERE rc.id = %s
              AND (
                    %s = 'Developer'
                    OR t.lab_id = %s
              )
            """,
            (
                component_id,
                session.get("role"),
                session["lab_id"]
            )
        )

        component = cursor.fetchone()

        current_app.logger.info(
            "DICTIONARY EDIT | component_id=%s | role=%s | "
            "lab_id=%s | component_found=%s",
            component_id,
            session.get("role"),
            session.get("lab_id"),
            bool(component)
        )

        if not component:
            flash(
                "Component not found or access denied.",
                "danger"
            )

            return redirect(
                url_for("test_builder.configure_test")
            )

        # ======================================================
        # 3. VALIDATE COMPONENT TYPE
        # ======================================================

        if component.get("component_type") != "dictionary_result":

            flash(
                "Invalid Dictionary Result component.",
                "danger"
            )

            return redirect(
                url_for(
                    "test_builder.component_list",
                    section_id=component["section_id"]
                )
            )

        # ======================================================
        # 4. READ DICTIONARY ID FROM COMPONENT CONTENT
        # ======================================================

        dictionary_id = None

        component_content = component.get("component_content")

        try:
         if component_content:

          if isinstance(component_content, str):
            content = json.loads(component_content)
         else:
            content = component_content

         if isinstance(content, dict):
            raw_dictionary_id = content.get("dictionary_id")

            if raw_dictionary_id is not None:
                dictionary_id = int(raw_dictionary_id)

        except (ValueError, TypeError, json.JSONDecodeError):

         current_app.logger.exception(
        "Invalid component_content for component_id=%s",
        component_id
    )


# ======================================================
# FALLBACK: READ DICTIONARY ID FROM COMPONENT SETTINGS
# ======================================================

        if not dictionary_id:

         cursor.execute("""
        SELECT setting_value
        FROM report_component_settings
        WHERE component_id = %s
          AND setting_key = 'dictionary_id'
        LIMIT 1
    """, (component_id,))

        dictionary_row = cursor.fetchone()

        if dictionary_row and dictionary_row.get("setting_value"):

         try:
            dictionary_id = int(
                dictionary_row["setting_value"]
            )

         except (ValueError, TypeError):
            dictionary_id = None


# ======================================================
# DEBUG LOG
# ======================================================

        current_app.logger.info(
    "DICTIONARY ID DEBUG | component_id=%s | "
    "component_content=%r | dictionary_id=%r",
    component_id,
    component_content,
    dictionary_id
)


# ======================================================
# 5. VALIDATE DICTIONARY ID
# ======================================================

        if not dictionary_id or dictionary_id <= 0:

         flash(
        "Dictionary ID is missing or invalid. "
        "Please check the component configuration.",
        "danger"
    )

         return redirect(
        url_for(
            "test_builder.component_list",
            section_id=component["section_id"]
        )
    )

        # ======================================================
        # 6. LOAD ASSOCIATED DICTIONARY
        # ======================================================

        cursor.execute(
            """
            SELECT
                id,
                dictionary_name,
                description
            FROM report_dictionaries
            WHERE id = %s
            """,
            (dictionary_id,)
        )

        dictionary = cursor.fetchone()

        if not dictionary:

            flash(
                "Associated dictionary was not found.",
                "danger"
            )

            return redirect(
                url_for(
                    "test_builder.component_list",
                    section_id=component["section_id"]
                )
            )

        # ======================================================
        # 7. HANDLE FORM SUBMISSION
        # ======================================================

        if request.method == "POST":

            component_name = request.form.get(
                "component_name",
                ""
            ).strip()

            display_order_raw = request.form.get(
                "display_order",
                ""
            ).strip()

            values = request.form.getlist(
                "dictionary_values[]"
            )

            # --------------------------------------------------
            # VALIDATE COMPONENT NAME
            # --------------------------------------------------

            if not component_name:

                flash(
                    "Component name is required.",
                    "danger"
                )

                return redirect(
                    url_for(
                        "test_builder.edit_dictionary_result",
                        component_id=component_id
                    )
                )

            # --------------------------------------------------
            # VALIDATE DISPLAY ORDER
            # --------------------------------------------------

            try:
                display_order = int(display_order_raw)

                if display_order < 1:
                    raise ValueError

            except (ValueError, TypeError):

                flash(
                    "Display order must be a positive integer.",
                    "danger"
                )

                return redirect(
                    url_for(
                        "test_builder.edit_dictionary_result",
                        component_id=component_id
                    )
                )

            # --------------------------------------------------
            # CLEAN DICTIONARY VALUES
            # --------------------------------------------------

            cleaned_values = [
                value.strip()
                for value in values
                if value and value.strip()
            ]

            if not cleaned_values:

                flash(
                    "Enter at least one dictionary value.",
                    "danger"
                )

                return redirect(
                    url_for(
                        "test_builder.edit_dictionary_result",
                        component_id=component_id
                    )
                )

            # --------------------------------------------------
            # REMOVE DUPLICATE VALUES
            # --------------------------------------------------

            normalized_values = [
                value.casefold()
                for value in cleaned_values
            ]

            if len(normalized_values) != len(set(normalized_values)):

                flash(
                    "Duplicate dictionary values are not allowed.",
                    "danger"
                )

                return redirect(
                    url_for(
                        "test_builder.edit_dictionary_result",
                        component_id=component_id
                    )
                )

            # --------------------------------------------------
            # UPDATE DATABASE TRANSACTIONALLY
            # --------------------------------------------------

            try:

                # Update component information.
                cursor.execute(
                    """
                    UPDATE report_components
                    SET
                        component_name = %s,
                        display_order = %s
                    WHERE id = %s
                    """,
                    (
                        component_name,
                        display_order,
                        component_id
                    )
                )

                # Delete old values belonging to this dictionary.
                cursor.execute(
                    """
                    DELETE FROM report_dictionary_values
                    WHERE dictionary_id = %s
                    """,
                    (dictionary_id,)
                )

                # Insert the new values.
                for order, value in enumerate(
                    cleaned_values,
                    start=1
                ):

                    cursor.execute(
                        """
                        INSERT INTO report_dictionary_values
                        (
                            dictionary_id,
                            value_text,
                            display_order
                        )
                        VALUES (%s, %s, %s)
                        """,
                        (
                            dictionary_id,
                            value,
                            order
                        )
                    )

                # Commit only after all operations succeed.
                db.commit()

                flash(
                    "Dictionary Result updated successfully.",
                    "success"
                )

                return redirect(
                    url_for(
                        "test_builder.component_list",
                        section_id=component["section_id"]
                    )
                )

            except Exception:

                db.rollback()

                current_app.logger.exception(
                    "Dictionary Result update failed "
                    "for component_id=%s",
                    component_id
                )

                flash(
                    "Update failed. Database changes were rolled back.",
                    "danger"
                )

                return redirect(
                    url_for(
                        "test_builder.edit_dictionary_result",
                        component_id=component_id
                    )
                )

        # ======================================================
        # 8. LOAD EXISTING DICTIONARY VALUES
        # ======================================================

        cursor.execute(
            """
            SELECT
                id,
                dictionary_id,
                value_text,
                display_order
            FROM report_dictionary_values
            WHERE dictionary_id = %s
            ORDER BY display_order, id
            """,
            (dictionary_id,)
        )

        dictionary_values = cursor.fetchall()

        # ======================================================
        # 9. RENDER EDITOR TEMPLATE
        # ======================================================

        return render_template(
            "test_builder/edit_dictionary_result.html",
            component=component,
            dictionary=dictionary,
            dictionary_values=dictionary_values
        )

    except Exception as e:

        if db:
            try:
                db.rollback()
            except Exception:
                current_app.logger.exception(
                    "Database rollback failed."
                )
        # FALLBACK: READ DICTIONARY ID FROM COMPONENT SETTINGS
        if not dictionary_id:

         cursor.execute("""
        SELECT setting_value
        FROM report_component_settings
        WHERE component_id = %s
          AND setting_key = 'dictionary_id'
        LIMIT 1
    """, (component_id,))

        dictionary_row = cursor.fetchone()

        if dictionary_row and dictionary_row.get("setting_value"):
         try:
            dictionary_id = int(dictionary_row["setting_value"])
         except (ValueError, TypeError):
            dictionary_id = None

        current_app.logger.exception(
            "Error loading Dictionary Result editor "
            "for component_id=%s",
            component_id
        )

        flash(
            f"Dictionary Result editor error: {str(e)}",
            "danger"
        )

        return redirect(
            url_for("test_builder.configure_test")
        )

    finally:

        if cursor:
            try:
                cursor.close()
            except Exception:
                current_app.logger.exception(
                    "Failed to close database cursor."
                )

        if db:
            try:
                db.close()
            except Exception:
                current_app.logger.exception(
                    "Failed to close database connection."
                )
    ############################################################
# EDIT PARAMETER
############################################################

@test_builder_bp.route(
    "/parameters/edit/<int:parameter_id>",
    methods=["GET", "POST"]
)
def edit_parameter(parameter_id):

    if "lab_id" not in session:
        return redirect(url_for("login"))

    db = get_db()
    cursor = db.cursor(pymysql.cursors.DictCursor)

    try:

        # -------------------------------------------------
        # LOAD PARAMETER
        # -------------------------------------------------
        cursor.execute("""
            SELECT
                pd.*
            FROM parameter_definition pd
            WHERE pd.id = %s
        """, (parameter_id,))

        parameter = cursor.fetchone()

        if not parameter:

            flash(
                "Parameter not found.",
                "danger"
            )

            return redirect(
                request.referrer or
                url_for(
                    "test_builder.configure_test_list"
                )
            )

        # -------------------------------------------------
        # UPDATE PARAMETER
        # -------------------------------------------------
        if request.method == "POST":

            display_name = request.form.get(
                "display_name",
                ""
            ).strip()

            short_name = request.form.get(
                "short_name",
                ""
            ).strip()

            unit = request.form.get(
                "unit",
                ""
            ).strip()

            method = request.form.get(
                "method",
                ""
            ).strip()

            reference_type = request.form.get(
                "reference_type",
                "normal"
            )

            data_type = request.form.get(
                "data_type",
                "numeric"
            )

            display_order = request.form.get(
                "display_order",
                1
            )

            editable = (
                1
                if request.form.get("editable")
                else 0
            )

            optional_field = (
                1
                if request.form.get("optional_field")
                else 0
            )

            highlight_abnormal = (
                1
                if request.form.get("highlight_abnormal")
                else 0
            )

            machine_readable = (
                1
                if request.form.get("machine_readable")
                else 0
            )

            # -------------------------------------------------
            # UPDATE
            # -------------------------------------------------
            cursor.execute("""
                UPDATE parameter_definition
                SET
                    display_name = %s,
                    short_name = %s,
                    unit = %s,
                    method = %s,
                    reference_type = %s,
                    data_type = %s,
                    display_order = %s,
                    editable = %s,
                    optional_field = %s,
                    highlight_abnormal = %s,
                    machine_readable = %s
                WHERE id = %s
            """, (
                display_name,
                short_name,
                unit,
                method,
                reference_type,
                data_type,
                display_order,
                editable,
                optional_field,
                highlight_abnormal,
                machine_readable,
                parameter_id
            ))

            db.commit()

            flash(
                "Parameter updated successfully.",
                "success"
            )

            return redirect(
                url_for(
                    "test_builder.parameter_list",
                    component_id=parameter["component_id"]
                )
            )

        # -------------------------------------------------
        # SHOW EDIT PAGE
        # -------------------------------------------------
        return render_template(
            "test_builder/edit_parameter.html",
            parameter=parameter
        )

    except Exception:

        db.rollback()
        raise

    finally:

        cursor.close()
        db.close()
@test_builder_bp.route(
    "/dictionary-reference-ranges/<int:component_id>"
)
def dictionary_reference_range_list(component_id):

    if "lab_id" not in session:
        return redirect(url_for("login"))

    db = get_db()
    cursor = db.cursor(pymysql.cursors.DictCursor)
    current_app.logger.info(
    "DICT REF DEBUG | role=%r | lab_id=%r | user_id=%r",
    session.get("role"),
    session.get("lab_id"),
    session.get("user_id")
)
    try:
        cursor.execute("""
            SELECT
                rc.id,
                rc.component_name,
                rc.component_type,
                rc.section_id,
                ts.section_name,
                t.test_name,
                t.lab_id AS test_lab_id
            FROM report_components rc
            JOIN test_sections ts
                ON rc.section_id = ts.id
            JOIN tests t
                ON rc.test_id = t.id
            WHERE rc.id = %s
              AND rc.component_type = 'dictionary_result'
              AND (
                    %s = 'Developer'
                    OR t.lab_id = %s
                    OR t.lab_id IS NULL
              )
        """, (
            component_id,
            session.get("role"),
            session.get("lab_id")
        ))

        component = cursor.fetchone()
        current_app.logger.info(
    "DICT REF COMPONENT | component_id=%s | result=%r",
    component_id,
    component
)
        if not component:
            flash("Dictionary Result component not found.", "danger")
            return redirect(url_for("test_builder.configure_test_list"))

        cursor.execute("""
            SELECT *
            FROM dictionary_component_reference_ranges
            WHERE component_id = %s
            ORDER BY age_from, id
        """, (component_id,))

        ranges = cursor.fetchall()

        return render_template(
            "test_builder/dictionary_reference_ranges.html",
            parameter=component,
            ranges=ranges
        )

    except Exception:
        current_app.logger.exception(
            "Dictionary reference range list failed | Component=%s",
            component_id
        )
        current_app.logger.exception(
    "DICT REF ROUTE ERROR"
)
        flash("Unable to load reference ranges.", "danger")
        return redirect(
            url_for(
                "test_builder.component_list",
                section_id=component["section_id"]
            ) if "component" in locals() and component
            else url_for("test_builder.configure_test_list")
        )

    finally:
        cursor.close()
        db.close()
@test_builder_bp.route(
    "/dictionary-reference-ranges/add/<int:component_id>",
    methods=["GET", "POST"]
)
def add_dictionary_reference_range(component_id):

    if "lab_id" not in session:
        return redirect(url_for("login"))

    db = get_db()
    cursor = db.cursor(pymysql.cursors.DictCursor)

    try:
        # Load component and verify access
        cursor.execute("""
            SELECT
                rc.id,
                rc.component_name,
                rc.component_type,
                rc.section_id,
                ts.section_name,
                t.test_name,
                t.lab_id AS test_lab_id
            FROM report_components rc
            JOIN test_sections ts
                ON rc.section_id = ts.id
            JOIN tests t
                ON rc.test_id = t.id
            WHERE rc.id = %s
              AND rc.component_type = 'dictionary_result'
              AND (
                    %s = 'Developer'
                    OR t.lab_id = %s
                    OR t.lab_id IS NULL
              )
        """, (
            component_id,
            session.get("role"),
            session.get("lab_id")
        ))

        component = cursor.fetchone()

        if not component:
            flash("Component not found or access denied.", "danger")
            return redirect(url_for("test_builder.configure_test_list"))

        if request.method == "POST":

            def decimal_or_none(value):
                value = (value or "").strip()
                return Decimal(value) if value else None

            try:
                age_from = decimal_or_none(request.form.get("age_from"))
                age_to = decimal_or_none(request.form.get("age_to"))

                lower_value = decimal_or_none(request.form.get("lower_value"))
                upper_value = decimal_or_none(request.form.get("upper_value"))

                critical_low = decimal_or_none(request.form.get("critical_low"))
                critical_high = decimal_or_none(request.form.get("critical_high"))

            except (InvalidOperation, ValueError):
                flash("Please enter valid numeric values.", "danger")
                return render_template(
                    "test_builder/add_dictionary_reference_range.html",
                    parameter=component
                )

            gender = request.form.get("gender", "").strip()
            age_unit = request.form.get("age_unit", "").strip()

            reference_text = (
                request.form.get("reference_text", "").strip() or None
            )

            interpretation = (
                request.form.get("interpretation", "").strip() or None
            )

            if gender not in ("Male", "Female", "Both"):
                flash("Invalid gender selection.", "danger")
                return render_template(
                    "test_builder/add_dictionary_reference_range.html",
                    parameter=component
                )

            if age_unit not in ("Day", "Month", "Year"):
                flash("Invalid age unit.", "danger")
                return render_template(
                    "test_builder/add_dictionary_reference_range.html",
                    parameter=component
                )

            if age_from is not None and age_to is not None and age_from > age_to:
                flash("Starting age cannot exceed ending age.", "danger")
                return render_template(
                    "test_builder/add_dictionary_reference_range.html",
                    parameter=component
                )

            if lower_value is not None and upper_value is not None and lower_value > upper_value:
                flash("Lower value cannot exceed upper value.", "danger")
                return render_template(
                    "test_builder/add_dictionary_reference_range.html",
                    parameter=component
                )

            if critical_low is not None and critical_high is not None and critical_low > critical_high:
                flash("Critical low cannot exceed critical high.", "danger")
                return render_template(
                    "test_builder/add_dictionary_reference_range.html",
                    parameter=component
                )

            cursor.execute("""
                INSERT INTO dictionary_component_reference_ranges
                (
                    component_id,
                    gender,
                    age_from,
                    age_to,
                    age_unit,
                    lower_value,
                    upper_value,
                    critical_low,
                    critical_high,
                    reference_text,
                    interpretation
                )
                VALUES
                (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """, (
                component_id,
                gender,
                age_from,
                age_to,
                age_unit,
                lower_value,
                upper_value,
                critical_low,
                critical_high,
                reference_text,
                interpretation
            ))

            db.commit()

            flash("Dictionary reference range added successfully.", "success")

            return redirect(
                url_for(
                    "test_builder.dictionary_reference_range_list",
                    component_id=component_id
                )
            )

        return render_template(
            "test_builder/add_dictionary_reference_range.html",
            parameter=component
        )

    except Exception:
        db.rollback()

        current_app.logger.exception(
            "Dictionary reference range add failed | Component=%s",
            component_id
        )

        flash("Unable to save reference range.", "danger")

        return redirect(
            url_for(
                "test_builder.dictionary_reference_range_list",
                component_id=component_id
            )
        )

    finally:
        cursor.close()
        db.close()
@test_builder_bp.route(
    "/dictionary-reference-ranges/edit/<int:range_id>",
    methods=["GET", "POST"]
)
def edit_dictionary_reference_range(range_id):

    if "lab_id" not in session:
        return redirect(url_for("login"))

    db = get_db()
    cursor = db.cursor(pymysql.cursors.DictCursor)

    try:
        # Load reference range and verify access
        cursor.execute("""
            SELECT
                dcr.*,
                rc.component_name,
                rc.component_type,
                rc.id AS component_id,
                rc.section_id,
                ts.section_name,
                t.test_name,
                t.lab_id AS test_lab_id
            FROM dictionary_component_reference_ranges dcr
            JOIN report_components rc
                ON dcr.component_id = rc.id
            JOIN test_sections ts
                ON rc.section_id = ts.id
            JOIN tests t
                ON rc.test_id = t.id
            WHERE dcr.id = %s
              AND rc.component_type = 'dictionary_result'
              AND (
                    %s = 'Developer'
                    OR t.lab_id = %s
                    OR t.lab_id IS NULL
              )
        """, (
            range_id,
            session.get("role"),
            session.get("lab_id")
        ))

        reference = cursor.fetchone()

        if not reference:
            flash("Reference range not found or access denied.", "danger")
            return redirect(
                url_for("test_builder.configure_test_list")
            )

        component = {
            "id": reference["component_id"],
            "component_name": reference["component_name"],
            "section_name": reference["section_name"],
            "test_name": reference["test_name"]
        }

        if request.method == "POST":

            def decimal_or_none(value):
                value = (value or "").strip()
                return Decimal(value) if value else None

            try:
                age_from = decimal_or_none(request.form.get("age_from"))
                age_to = decimal_or_none(request.form.get("age_to"))

                lower_value = decimal_or_none(request.form.get("lower_value"))
                upper_value = decimal_or_none(request.form.get("upper_value"))

                critical_low = decimal_or_none(request.form.get("critical_low"))
                critical_high = decimal_or_none(request.form.get("critical_high"))

            except (InvalidOperation, ValueError):
                flash("Please enter valid numeric values.", "danger")
                return render_template(
                    "test_builder/add_dictionary_reference_range.html",
                    parameter=component,
                    reference=reference,
                    edit_mode=True
                )

            gender = request.form.get("gender", "").strip()
            age_unit = request.form.get("age_unit", "").strip()

            reference_text = (
                request.form.get("reference_text", "").strip() or None
            )

            interpretation = (
                request.form.get("interpretation", "").strip() or None
            )

            if gender not in ("Male", "Female", "Both"):
                flash("Invalid gender selection.", "danger")
                return render_template(
                    "test_builder/add_dictionary_reference_range.html",
                    parameter=component,
                    reference=reference,
                    edit_mode=True
                )

            if age_unit not in ("Day", "Month", "Year"):
                flash("Invalid age unit.", "danger")
                return render_template(
                    "test_builder/add_dictionary_reference_range.html",
                    parameter=component,
                    reference=reference,
                    edit_mode=True
                )

            if age_from is not None and age_to is not None and age_from > age_to:
                flash("Starting age cannot exceed ending age.", "danger")
                return render_template(
                    "test_builder/add_dictionary_reference_range.html",
                    parameter=component,
                    reference=reference,
                    edit_mode=True
                )

            if lower_value is not None and upper_value is not None and lower_value > upper_value:
                flash("Lower value cannot exceed upper value.", "danger")
                return render_template(
                    "test_builder/add_dictionary_reference_range.html",
                    parameter=component,
                    reference=reference,
                    edit_mode=True
                )

            if critical_low is not None and critical_high is not None and critical_low > critical_high:
                flash("Critical low cannot exceed critical high.", "danger")
                return render_template(
                    "test_builder/add_dictionary_reference_range.html",
                    parameter=component,
                    reference=reference,
                    edit_mode=True
                )

            cursor.execute("""
                UPDATE dictionary_component_reference_ranges
                SET
                    gender = %s,
                    age_from = %s,
                    age_to = %s,
                    age_unit = %s,
                    lower_value = %s,
                    upper_value = %s,
                    critical_low = %s,
                    critical_high = %s,
                    reference_text = %s,
                    interpretation = %s
                WHERE id = %s
            """, (
                gender,
                age_from,
                age_to,
                age_unit,
                lower_value,
                upper_value,
                critical_low,
                critical_high,
                reference_text,
                interpretation,
                range_id
            ))

            db.commit()

            flash("Reference range updated successfully.", "success")

            return redirect(
                url_for(
                    "test_builder.dictionary_reference_range_list",
                    component_id=reference["component_id"]
                )
            )

        return render_template(
            "test_builder/add_dictionary_reference_range.html",
            parameter=component,
            reference=reference,
            edit_mode=True
        )

    except Exception:
        db.rollback()

        current_app.logger.exception(
            "Dictionary reference range edit failed | Range=%s",
            range_id
        )

        flash("Unable to update reference range.", "danger")

        return redirect(
            url_for("test_builder.configure_test_list")
        )

    finally:
        cursor.close()
        db.close()
@test_builder_bp.route(
    "/dictionary-reference-ranges/delete/<int:range_id>",
    methods=["POST"]
)
def delete_dictionary_reference_range(range_id):

    if "lab_id" not in session:
        return redirect(url_for("login"))

    db = get_db()
    cursor = db.cursor(pymysql.cursors.DictCursor)

    try:
        cursor.execute("""
            SELECT
                dcr.id,
                dcr.component_id,
                rc.section_id
            FROM dictionary_component_reference_ranges dcr
            JOIN report_components rc
                ON dcr.component_id = rc.id
            JOIN tests t
                ON rc.test_id = t.id
            WHERE dcr.id = %s
              AND rc.component_type = 'dictionary_result'
              AND (
                    %s = 'Developer'
                    OR t.lab_id = %s
                    OR t.lab_id IS NULL
              )
        """, (
            range_id,
            session.get("role"),
            session.get("lab_id")
        ))

        reference = cursor.fetchone()

        if not reference:
            flash("Reference range not found or access denied.", "danger")
            return redirect(
                url_for("test_builder.configure_test_list")
            )

        cursor.execute("""
            DELETE FROM dictionary_component_reference_ranges
            WHERE id = %s
        """, (range_id,))

        db.commit()

        flash("Reference range deleted successfully.", "success")

        return redirect(
            url_for(
                "test_builder.dictionary_reference_range_list",
                component_id=reference["component_id"]
            )
        )

    except Exception:
        db.rollback()

        current_app.logger.exception(
            "Dictionary reference range deletion failed | Range=%s",
            range_id
        )

        flash("Unable to delete reference range.", "danger")

        return redirect(
            url_for("test_builder.configure_test_list")
        )

    finally:
        cursor.close()
        db.close()