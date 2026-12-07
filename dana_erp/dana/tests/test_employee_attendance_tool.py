import json
from unittest.mock import patch

import frappe
from frappe.handler import execute_cmd
from frappe.tests import IntegrationTestCase
from werkzeug.wrappers import Request

ATTENDANCE_DATE = "2030-01-07"
HRMS_ROUTE = "hrms.hr.doctype.employee_attendance_tool.employee_attendance_tool.mark_employee_attendance"
LEGACY_ROUTES = (
    "dana.hooks.mark_employee_attendance_custom",
    "erpnext.hr.doctype.employee_attendance_tool.employee_attendance_tool.mark_employee_attendance",
)


class TestEmployeeAttendanceTool(IntegrationTestCase):
    def setUp(self):
        super().setUp()
        frappe.db.savepoint("employee_attendance_tool")
        self.addCleanup(frappe.db.rollback, save_point="employee_attendance_tool")
        self.addCleanup(frappe.set_user, frappe.session.user)

        suffix = frappe.generate_hash(length=6)
        self.company = frappe.get_doc(
            doctype="Company",
            company_name=f"Attendance Test {suffix}",
            abbr=suffix,
            country="United States",
            default_currency="USD",
            chart_of_accounts="Standard",
        ).insert()
        self.hr_user = frappe.get_doc(
            doctype="User",
            email=f"attendance-test-{suffix}@example.com",
            first_name="Attendance Test HR Manager",
            send_welcome_email=0,
            roles=[{"role": "HR Manager"}],
        ).insert()
        frappe.set_user(self.hr_user.name)

    def test_half_day_only_with_blank_full_day_status(self):
        attendance = self.make_pending_half_day()

        self.mark_current_tool(attendance, full_day_employees=[], status="")

        self.assert_half_day_updated(attendance)

    def test_mixed_half_day_and_full_day(self):
        attendance = self.make_pending_half_day()
        full_day = self.make_employee("Full Day")

        self.mark_current_tool(
            attendance, full_day_employees=[full_day.name], status="Present"
        )

        self.assert_full_day_present(full_day)
        self.assert_half_day_updated(attendance)

    def test_legacy_routes_accept_employee_dicts_and_full_day_arguments(self):
        for index, route in enumerate(LEGACY_ROUTES):
            with self.subTest(route=route):
                employee = self.make_employee(f"Legacy {index}")
                self.call_route(
                    route,
                    employee_list=json.dumps(
                        [
                            {
                                "employee": employee.name,
                                "employee_name": employee.employee_name,
                            }
                        ]
                    ),
                    status="Present",
                    date=ATTENDANCE_DATE,
                    company=self.company.name,
                    late_entry="1",
                    early_exit="1",
                )

                attendance = self.assert_full_day_present(employee)
                self.assertEqual(attendance.late_entry, 1)
                self.assertEqual(attendance.early_exit, 1)

    def make_employee(self, name, leave_approver=None):
        return frappe.get_doc(
            doctype="Employee",
            first_name=name,
            naming_series="HR-EMP-",
            company=self.company.name,
            leave_approver=leave_approver,
            gender="Female",
            date_of_birth="1990-01-01",
            date_of_joining="2020-01-01",
            status="Active",
        ).insert()

    def make_pending_half_day(self):
        employee = self.make_employee("Half Day", leave_approver=self.hr_user.name)
        leave_type = frappe.get_doc(
            doctype="Leave Type",
            leave_type_name=f"Unpaid Leave {self.company.abbr}",
            is_lwp=1,
            include_holiday=1,
        ).insert()
        holiday_list = frappe.get_doc(
            doctype="Holiday List",
            holiday_list_name=f"Attendance Holidays {self.company.abbr}",
            from_date="2030-01-01",
            to_date="2030-12-31",
        ).insert()
        frappe.get_doc(
            doctype="Holiday List Assignment",
            applicable_for="Employee",
            assigned_to=employee.name,
            holiday_list=holiday_list.name,
            from_date="2030-01-01",
        ).insert().submit()
        leave = frappe.get_doc(
            doctype="Leave Application",
            employee=employee.name,
            company=self.company.name,
            leave_type=leave_type.name,
            from_date=ATTENDANCE_DATE,
            to_date=ATTENDANCE_DATE,
            half_day=1,
            half_day_date=ATTENDANCE_DATE,
            leave_approver=self.hr_user.name,
        ).insert()
        leave.status = "Approved"
        leave.submit()

        attendance = frappe.get_doc(
            "Attendance",
            {"employee": employee.name, "attendance_date": ATTENDANCE_DATE},
        )
        self.assertEqual(attendance.status, "Half Day")
        self.assertEqual(attendance.docstatus, 1)
        self.assertEqual(attendance.half_day_status, "Present")
        self.assertEqual(attendance.modify_half_day_status, 1)
        self.assertEqual(attendance.leave_type, leave_type.name)
        return attendance

    def mark_current_tool(self, attendance, full_day_employees, status):
        self.call_route(
            HRMS_ROUTE,
            employee_list=json.dumps(full_day_employees),
            status=status,
            date=ATTENDANCE_DATE,
            late_entry="0",
            early_exit="0",
            shift="",
            mark_half_day="true",
            half_day_status="Absent",
            half_day_employee_list=json.dumps([attendance.employee]),
        )

    def call_route(self, route, **payload):
        request = Request.from_values(method="POST", data=payload)
        with (
            patch.object(frappe.local, "request", request, create=True),
            patch.object(
                frappe.local, "form_dict", frappe._dict(request.form), create=True
            ),
        ):
            execute_cmd(route)

    def assert_half_day_updated(self, attendance):
        leave_type = attendance.leave_type
        self.assertEqual(self.attendance_names(attendance.employee), [attendance.name])
        attendance.reload()
        self.assertEqual(attendance.docstatus, 1)
        self.assertEqual(attendance.status, "Half Day")
        self.assertEqual(attendance.half_day_status, "Absent")
        self.assertEqual(attendance.modify_half_day_status, 0)
        self.assertEqual(attendance.leave_type, leave_type)

    def assert_full_day_present(self, employee):
        names = self.attendance_names(employee.name)
        self.assertEqual(len(names), 1)
        attendance = frappe.get_doc("Attendance", names[0])
        self.assertEqual(attendance.docstatus, 1)
        self.assertEqual(attendance.status, "Present")
        self.assertEqual(attendance.employee_name, employee.employee_name)
        self.assertEqual(attendance.company, employee.company)
        return attendance

    def attendance_names(self, employee):
        return frappe.get_list(
            "Attendance",
            filters={"employee": employee, "attendance_date": ATTENDANCE_DATE},
            pluck="name",
        )
