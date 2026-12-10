import unittest
from custom_components.hottub_manager.supervised_request import validate_request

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
