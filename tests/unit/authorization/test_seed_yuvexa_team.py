from app.modules.authorization.seeder import DEFAULT_DEPARTMENTS, DEFAULT_DESIGNATIONS
from scripts.seed_yuvexa_team import YUVEXA_TEAM_ROSTER


def test_yuvexa_team_roster_and_catalogs() -> None:
    dept_names = {name for name, _ in DEFAULT_DEPARTMENTS}
    assert {"Sales", "IT", "People & HR"}.issubset(dept_names)
    assert {"Sales Head", "Sales Executive", "IT Engineer"}.issubset(set(DEFAULT_DESIGNATIONS))

    emails = [m.work_email for m in YUVEXA_TEAM_ROSTER]
    codes = [m.employee_code for m in YUVEXA_TEAM_ROSTER]
    assert len(emails) == len(set(emails)) == 9
    assert len(codes) == len(set(codes)) == 9
    assert all(e.endswith("@yuvexa.co.in") for e in emails)

    by_email = {m.work_email: m for m in YUVEXA_TEAM_ROSTER}
    assert by_email["adityapai@yuvexa.co.in"].role_code == "super_admin"
    assert by_email["adityapai@yuvexa.co.in"].department_name == "Sales"
    assert by_email["anagharprabhu@yuvexa.co.in"].role_code == "hr_admin"
    assert by_email["anagharprabhu@yuvexa.co.in"].department_name == "People & HR"
    assert by_email["chiragshetty@yuvexa.co.in"].department_name == "IT"
    assert by_email["darshanurs@yuvexa.co.in"].department_name == "IT"
    assert by_email["chandramouli@yuvexa.co.in"].role_code == "employee"
    assert by_email["chandramouli@yuvexa.co.in"].department_name == "IT"
    assert by_email["chandramouli@yuvexa.co.in"].designation_title == "IT Engineer"
    assert by_email["chandramouli@yuvexa.co.in"].status == "Active"
    assert by_email["dhanushurs@yuvexa.co.in"].department_name == "Sales"
    assert by_email["krishnkumar@yuvexa.co.in"].department_name == "Sales"
    assert by_email["sindhuri@yuvexa.co.in"].department_name == "Sales"
    assert by_email["ganeshm@yuvexa.co.in"].department_name == "Sales"
    assert by_email["ganeshm@yuvexa.co.in"].status == "Suspended"
