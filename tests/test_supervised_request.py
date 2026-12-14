import unittest
from custom_components.hottub_manager.supervised_request import validate_request,validate_automatic_request

class RequestTests(unittest.TestCase):
    def test_confirmation_required_for_execution_and_recovery(self):
        for command,data in (("execute",{"token":"token"}),("review_recovery",{"operation":"op","target":35.5})):
            with self.assertRaisesRegex(ValueError,"confirmation"):
                validate_request(command,data,False)
            validate_request(command,data,True)
    def test_rejects_extra_missing_and_bad_fields(self):
        for command,data in (("execute",{}),("prepare",{"target":35.5,"token":"x"}),
                             ("cancel",{"target":35.5}),("prepare",{"target":35.2}),
                             ("prepare",{"target":True}),("execute",{"token":""}),
                             ("execute",{"token":"x"*129}),("execute",{"token":"\u2603"}),("prepare",{"target":float("nan")})):
            with self.subTest(command=command,data=data),self.assertRaises(ValueError):
                validate_request(command,data,True)
    def test_prepare_and_read_only_commands(self):
        validate_request("prepare",{"target":35.5},False)
        validate_request("cancel",{},False)
        validate_request("inspect_recovery",{},False)

    def test_automatic_start_requires_exact_explicit_confirmation(self):
        for confirm in (False,None,1,"true"):
            with self.assertRaises(ValueError):
                validate_automatic_request("start",{},confirm)
        validate_automatic_request("start",{},True)
        validate_automatic_request("status",{},False)
        validate_automatic_request("cancel",{},False)
        for command in ("status","start","resume","cancel"):
            with self.assertRaises(ValueError):
                validate_automatic_request(command,{"target":28},True)
        with self.assertRaises(ValueError):
            validate_automatic_request("prepare",{},True)

    def test_resume_requires_confirmation_and_no_target_override(self):
        for confirm in (False,None,1,"true"):
            with self.assertRaises(ValueError):
                validate_automatic_request("resume",{},confirm)
        validate_automatic_request("resume",{},True)
        with self.assertRaises(ValueError):
            validate_automatic_request("resume",{"target":28},True)

    def test_local_test_requires_both_explicit_confirmations(self):
        for command,data in (("prepare_local",{"target":35.5}),("execute_local",{"token":"permit"})):
            for confirm in (False,None,1,"true"):
                with self.assertRaises(ValueError):
                    validate_request(command,data,confirm)
            validate_request(command,data,True)

    def test_local_resume_requires_explicit_confirmation_and_no_target(self):
        for confirm in (False,None,1,"true"):
            with self.assertRaises(ValueError):
                validate_automatic_request("resume_local",{},confirm)
        validate_automatic_request("resume_local",{},True)
        with self.assertRaises(ValueError):
            validate_automatic_request("resume_local",{"target":28},True)

    def test_probe_requires_explicit_local_confirmation_and_exact_fields(self):
        for command,data in (("prepare_probe",{"target":28}),("execute_probe",{"token":"permit"})):
            for confirm in (False,None,1,"true"):
                with self.assertRaises(ValueError):
                    validate_request(command,data,confirm)
            validate_request(command,data,True)
            with self.assertRaises(ValueError):
                validate_request(command,data|{"automatic":True},True)
