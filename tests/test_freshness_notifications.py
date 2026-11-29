"""Offline tests for automated freshness and idempotent GitHub notifications."""
from __future__ import annotations

import importlib.util
import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path


ROOT=Path(__file__).resolve().parents[1]

def load_module(name,script):
    spec=importlib.util.spec_from_file_location(name,ROOT/"scripts"/script)
    module=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module

fresh=load_module("freshness_test","build-freshness.py")
notify=load_module("notify_test","notify-monitor.py")
IST=timezone(timedelta(hours=5,minutes=30))


def fixture(*,imported, previous=None, errors=None):
    return {"imported_months":imported,"errors":errors or [],"status":"complete",
            "checked_at":"2026-12-10T02:00:00+00:00","missing_months":[]}


class FreshnessTests(unittest.TestCase):
    def test_previous_month_uses_ist_year_boundary(self):
        self.assertEqual(fresh.previous_month(datetime(2027,1,3,tzinfo=IST)),"2026-12")
        self.assertEqual(fresh.previous_month(datetime(2026,12,1,tzinfo=IST)),"2026-11")

    def test_after_month_end_waiting_is_not_prematurely_overdue(self):
        status=fresh.status_for(datetime(2026,12,6,tzinfo=IST),
                fixture(imported=["2026-09","2026-10"]))
        self.assertEqual(status["expectedReportMonth"],"2026-11")
        self.assertEqual(status["status"],"awaiting_publication")
        self.assertEqual(status["reportingLagMonths"],1)

    def test_report_becomes_overdue_on_fifteenth_ist(self):
        status=fresh.status_for(datetime(2026,12,15,tzinfo=IST),
                fixture(imported=["2026-10"]))
        self.assertEqual(status["status"],"overdue")

    def test_two_reporting_months_late_warns_immediately(self):
        status=fresh.status_for(datetime(2027,1,1,tzinfo=IST),
                fixture(imported=["2026-10"]))
        self.assertEqual(status["status"],"overdue")
        self.assertEqual(status["reportingLagMonths"],2)

    def test_same_day_new_month_is_current(self):
        status=fresh.status_for(datetime(2026,12,6,tzinfo=IST),
                fixture(imported=["2026-10","2026-11"]),
                fixture(imported=["2026-10"]))
        self.assertEqual(status["status"],"current")
        self.assertEqual(status["newlyImportedMonths"],["2026-11"])

    def test_failed_download_does_not_look_healthy(self):
        status=fresh.status_for(datetime(2026,12,7,tzinfo=IST),
                fixture(imported=["2026-10","2026-11"]),
                import_outcome="failure")
        self.assertEqual(status["status"],"import_failed")
        self.assertEqual(status["importOutcome"],"failure")

    def test_source_catalog_error_takes_precedence_over_old_valid_data(self):
        status=fresh.status_for(datetime(2026,12,7,tzinfo=IST),
                fixture(imported=["2026-11"],errors=[{"month":"2026-11","error":"404"}]))
        self.assertEqual(status["status"],"import_failed")

    def test_imported_comparison_does_not_reannounce_unmodified_source(self):
        current=fixture(imported=["2026-10","2026-11"])
        result=fresh.status_for(datetime(2026,12,20,tzinfo=IST),current,current)
        self.assertEqual(result["newlyImportedMonths"],[])


class FakeIssues:
    def __init__(self):
        self.by={}
    def by_title(self,title):
        return self.by.get(title)
    def open_or_reopen(self,title,body):
        old=self.by.get(title)
        if old and old["state"]=="open":
            return False,old,"already_open"
        if old:
            old.update(state="open",body=body)
            return True,old,"reopened"
        obj={"number":len(self.by)+1,"title":title,"body":body,"state":"open",
             "html_url":"https://github.com/test/repo/issues/"+str(len(self.by)+1)}
        self.by[title]=obj
        return True,obj,"created"
    def close_if_open(self,title):
        issue=self.by.get(title)
        if issue is None or issue["state"]!="open":
            return False
        issue["state"]="closed"
        return True


class NotificationTests(unittest.TestCase):
    def setUp(self):
        self.directory=tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root=Path(self.directory.name)
        (self.root/"dashboard/data").mkdir(parents=True)
        self.client=FakeIssues()
        self.month="2026-11"
        self.write_status("current",["2026-11"])
        self.write_alerts()

    def write_status(self,status,new_months):
        (self.root/"dashboard/data/freshness.json").write_text(json.dumps({
           "status":status,"latestImportedMonth":self.month,
           "expectedReportMonth":self.month,"checkedAt":"2026-12-07T02:00:00+00:00",
           "importOutcome":"success","newlyImportedMonths":new_months,
        }),encoding="utf-8")

    def write_alerts(self):
        sample=[]
        for direction,change in (("down","-15"),("up","19")):
            sample.append({
              "month":self.month,"period":"yoy","entityType":"plaza","id":"nhai:1",
              "name":"Test Plaza","direction":direction,"changePct":change,"changeCr":change,
              "qualification":"physical_plaza_only",
            })
        (self.root/"dashboard/data/alerts.json").write_text(
          json.dumps({"alerts":sample}),encoding="utf-8")

    def send(self,workflow_result="success"):
        return notify.notify(self.root,"test/repo","unused",workflow_result,
            "https://github.com/test/repo/actions/runs/123",issue_client=self.client)

    def test_new_month_creates_exactly_one_digest(self):
        first=self.send()
        second=self.send()
        self.assertEqual([event["name"] for event in first["events"]],["monthly_alert_digest"])
        self.assertEqual([event["name"] for event in second["events"]],[])
        issue=self.client.by[notify.FAILURE_TITLE] if notify.FAILURE_TITLE in self.client.by else None
        self.assertIsNone(issue)
        title=f"[Toll Monitor] Monthly collection alerts: {self.month}"
        self.assertEqual(self.client.by[title]["state"],"open")
        self.assertIn("Largest verified/qualified declines",self.client.by[title]["body"])

    def test_no_new_report_does_not_create_digest(self):
        self.write_status("current",[])
        self.assertEqual(self.send()["events"],[])
        self.assertEqual(len(self.client.by),0)

    def test_overdue_issue_is_deduplicated_and_closes_on_recovery(self):
        self.write_status("overdue",[])
        self.send()
        self.send()
        self.assertEqual(list(self.client.by),[notify.STALE_TITLE])
        self.write_status("current",[])
        last=self.send()
        self.assertEqual(self.client.by[notify.STALE_TITLE]["state"],"closed")
        self.assertEqual(last["events"][0]["name"],"source_recovered")

    def test_failed_workflow_still_creates_issue(self):
        self.write_status("current",[])
        self.send(workflow_result="failure")
        self.assertEqual(self.client.by[notify.FAILURE_TITLE]["state"],"open")
        self.send(workflow_result="success")
        self.assertEqual(self.client.by[notify.FAILURE_TITLE]["state"],"closed")

    def test_import_step_failure_triggers_issue_even_if_outer_job_succeeds(self):
        self.write_status("import_failed",[])
        self.send(workflow_result="success")
        self.assertEqual(self.client.by[notify.FAILURE_TITLE]["state"],"open")

    def test_smtp_is_opt_in_and_never_needs_raw_credentials_in_repo(self):
        config=notify.email_config({})
        self.assertIsNone(config)
        with self.assertRaises(ValueError):
            notify.email_config({
                "SMTP_HOST":"smtp.example","SMTP_USER":"user","SMTP_PASSWORD":"secret",
                "ALERT_EMAIL_FROM":"sender@example.com","ALERT_EMAIL_TO":"bad\nrecipient",
            })


if __name__=="__main__":
    unittest.main()
