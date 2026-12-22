import time
import json
import textwrap
import os

from stackamole.models import Stack
from stackamole.stackamole import StackamoleXBlock
from stackamole.common import (
    DEFAULT_SETTINGS,
    get_stack,
    update_stack_fields,
    get_xblock_settings
)

from common.djangoapps.student.models import AnonymousUserId
from fs.osfs import OSFS
from lxml import etree
from unittest.mock import Mock, patch, DEFAULT
from webob import Request
from django.contrib.auth.models import User
from django.test import TestCase
from workbench.runtime import WorkbenchRuntime
from xblock.fields import ScopeIds
from xblock.runtime import KvsFieldData, DictKeyValueStore
from xblock.scorable import Score
from xblock.test.test_parsing import XmlTest
from opaque_keys.edx.locator import LibraryUsageLocatorV2


def make_request(data, method='POST'):
    """
    Make a webob JSON request

    """
    request = Request.blank('/')
    request.method = 'POST'
    request.body = json.dumps(data).encode('utf-8') if data is not None else ""
    request.method = method
    return request


class TestStackamoleXBlockHTML(TestCase):
    """
    Basic lint/validation checks for the static content bundled with
    the XBlock.

    """

    def test_static(self):
        static_files = ['main.html', 'lab.html']
        for static_file in static_files:
            etree.parse(
                os.path.join('stackamole', 'static', 'html', static_file),
                etree.HTMLParser(recover=False))


class TestStackamoleXBlockParsing(XmlTest, TestCase):
    def test_parsing_deprecated(self):
        block = self.parse_xml_to_block(textwrap.dedent("""\
    <?xml version='1.0' encoding='utf-8'?>
    <stackamole
      stack_template_path='hot_lab.yaml'
      stack_user_name='training'
      stack_protocol='rdp'
      launch_timeout='900'>
      <provider name='provider1' capacity='-1' />
      <provider name='provider2' capacity='30' template='hot_lab2.yaml'
        environment='hot_env2.yaml' />
      <provider name='provider3' capacity='0' template='hot_lab3.yaml'
        environment='hot_env3.yaml' />
      <port name='server1' number='3389' />
      <port name='server2' number='3390' />
      <test>
        Multi-line
        test 1
      </test>
      <test>
        Multi-line
        test 2
      </test>
    </stackamole>
        """).encode('utf-8'))

        self.assertIsInstance(block, StackamoleXBlock)
        self.assertEqual(block.stack_template_path, "hot_lab.yaml")
        self.assertEqual(block.stack_user_name, "training")
        self.assertEqual(block.stack_protocol, "rdp")
        self.assertEqual(block.launch_timeout, 900)
        self.assertEqual(len(block.providers), 3)
        self.assertEqual(block.providers[0]["name"], "provider1")
        self.assertEqual(block.providers[0]["capacity"], -1)
        self.assertNotIn("template", block.providers[0])
        self.assertNotIn("environment", block.providers[0])
        self.assertEqual(block.providers[1]["template"], "hot_lab2.yaml")
        self.assertEqual(block.providers[1]["capacity"], 30)
        self.assertEqual(block.providers[2]["environment"], "hot_env3.yaml")
        self.assertEqual(len(block.ports), 2)
        self.assertEqual(block.ports[0]["number"], 3389)
        self.assertEqual(block.ports[1]["name"], "server2")
        self.assertEqual(len(block.tests), 2)
        self.assertEqual(block.tests[0], "Multi-line\ntest 1\n")
        self.assertEqual(block.tests[1], "Multi-line\ntest 2\n")

    def test_parsing_capacity_empty_values(self):
        block = self.parse_xml_to_block(textwrap.dedent("""\
    <?xml version='1.0' encoding='utf-8'?>
    <stackamole
      stack_template_path='hot_lab.yaml'
      stack_user_name='training'>
      <provider name='provider1'
        environment='hot_env1.yaml' />
      <provider name='provider2' capacity=''
        environment='hot_env2.yaml' />
      <provider name='provider3' capacity='None'
        environment='hot_env3.yaml' />
    </stackamole>
        """).encode('utf-8'))

        self.assertEqual(block.providers[0]["capacity"], -1)
        self.assertEqual(block.providers[1]["capacity"], -1)
        self.assertEqual(block.providers[2]["capacity"], -1)

    def test_parsing_deprecated_requires_name(self):
        with self.assertRaises(KeyError):
            self.parse_xml_to_block(textwrap.dedent("""\
        <?xml version='1.0' encoding='utf-8'?>
        <stackamole
          stack_user_name='training'>
          <provider capacity='20' environment='hot_env1.yaml' />
        </stackamole>
            """).encode('utf-8'))

    def test_parsing_deprecated_doesnt_require_template(self):
        self.parse_xml_to_block(textwrap.dedent("""\
    <?xml version='1.0' encoding='utf-8'?>
    <stackamole
      stack_user_name='training'>
      <provider name='provider1' capacity='20'
        environment='hot_env1.yaml' />
    </stackamole>
        """).encode('utf-8'))

    def test_parsing_new(self):
        block = self.parse_xml_to_block(textwrap.dedent("""\
    <?xml version='1.0' encoding='utf-8'?>
    <stackamole xmlns:option="http://code.edx.org/xblock/option"
      stack_template_path='hot_lab.yaml'
      stack_user_name='training'
      stack_protocol='rdp'
      launch_timeout='900'>
      <option:providers>
        - name: provider1
          capacity: 20
          template: hot_lab1.yaml
          environment: hot_env1.yaml
        - name: provider2
          capacity: 30
          template: hot_lab2.yaml
          environment: hot_env2.yaml
        - name: provider3
          capacity: 0
          environment: hot_env3.yaml
      </option:providers>
      <option:ports>
        - name: server1
          number: 3389
        - name: server2
          number: 3390
      </option:ports>
      <option:tests>
        - |
          Multi-line
          test 1
        - |
          Multi-line
          test 2
      </option:tests>
    </stackamole>
            """).encode('utf-8'))

        self.assertIsInstance(block, StackamoleXBlock)
        self.assertEqual(block.stack_template_path, "hot_lab.yaml")
        self.assertEqual(block.stack_user_name, "training")
        self.assertEqual(block.stack_protocol, "rdp")
        self.assertEqual(block.launch_timeout, 900)
        self.assertEqual(len(block.providers), 3)
        self.assertEqual(block.providers[0]["name"], "provider1")
        self.assertEqual(block.providers[0]["template"], "hot_lab1.yaml")
        self.assertEqual(block.providers[1]["capacity"], 30)
        self.assertEqual(block.providers[2]["environment"], "hot_env3.yaml")
        self.assertEqual(len(block.ports), 2)
        self.assertEqual(block.ports[0]["number"], 3389)
        self.assertEqual(block.ports[1]["name"], "server2")
        self.assertEqual(len(block.tests), 2)
        self.assertEqual(block.tests[0], "Multi-line\ntest 1\n")
        self.assertEqual(block.tests[1], "Multi-line\ntest 2\n")

    def test_parsing_allow_reset(self):
        block = self.parse_xml_to_block(textwrap.dedent("""\
    <?xml version='1.0' encoding='utf-8'?>
    <stackamole
      stack_template_path='hot_lab.yaml'
      stack_user_name='training'
      allow_reset='false'>
    </stackamole>
        """).encode('utf-8'))

        self.assertIsInstance(block, StackamoleXBlock)
        self.assertEqual(block.allow_reset, False)

    def test_parsing_allow_reset_default(self):
        block = self.parse_xml_to_block(textwrap.dedent("""\
    <?xml version='1.0' encoding='utf-8'?>
    <stackamole
      stack_template_path='hot_lab.yaml'
      stack_user_name='training'>
    </stackamole>
        """).encode('utf-8'))

        # the reset button is enabled by default
        self.assertEqual(block.allow_reset, True)

    def test_student_view(self):
        block = self.parse_xml_to_block(textwrap.dedent("""\
    <?xml version='1.0' encoding='utf-8'?>
    <stackamole xmlns:option="http://code.edx.org/xblock/option"
    stack_template_path='hot_lab.yaml'
    stack_user_name='training'
    stack_protocol='rdp'
    launch_timeout='900'>
    </stackamole>
            """).encode('utf-8'))

        course_id = Mock(course='course', run='run')
        student_id = 'student'
        mock_get_block_ids = Mock(return_value=(course_id, student_id))
        stack = Mock(port='port')
        mock_create_stack = Mock(return_value=stack)

        with patch.multiple(
                block,
                get_block_ids=mock_get_block_ids,
                create_stack=mock_create_stack):

            frag = block.student_view({})
            self.assertNotEqual(frag.content, "")

    def test_student_view_allow_reset(self):
        block = self.parse_xml_to_block(textwrap.dedent("""\
    <?xml version='1.0' encoding='utf-8'?>
    <stackamole xmlns:option="http://code.edx.org/xblock/option"
      stack_template_path='hot_lab.yaml'
      stack_user_name='training'>
    </stackamole>
            """).encode('utf-8'))

        course_id = Mock(course='course', run='run')
        student_id = 'student'
        mock_get_block_ids = Mock(return_value=(course_id, student_id))
        stack = Mock(port='port')
        mock_create_stack = Mock(return_value=stack)

        with patch.multiple(
                block,
                get_block_ids=mock_get_block_ids,
                create_stack=mock_create_stack):

            # by default, the reset button is displayed
            frag = block.student_view({})
            self.assertIn('value="Reset" class="reset"', frag.content)

        # disable the reset button
        block.allow_reset = False
        with patch.multiple(
                block,
                get_block_ids=mock_get_block_ids,
                create_stack=mock_create_stack):

            # assert that the reset button is not displayed
            frag = block.student_view({})
            self.assertNotIn('value="Reset" class="reset"', frag.content)

    def test_author_view(self):
        block = self.parse_xml_to_block(textwrap.dedent("""\
    <?xml version='1.0' encoding='utf-8'?>
    <stackamole xmlns:option="http://code.edx.org/xblock/option"
    stack_template_path='hot_lab.yaml'
    stack_user_name='training'
    stack_protocol='rdp'
    launch_timeout='900'>
    </stackamole>
            """).encode('utf-8'))
        block.scope_ids = block.scope_ids._replace(
            usage_id=LibraryUsageLocatorV2.from_string(
                "lb:org:lib:stackamole:test"))

        frag1 = block.student_view({})
        frag2 = block.author_view({})
        # in a library context, student view will return the author view
        self.assertEqual(frag1.content, frag2.content)
        # author view returns an empty fragment
        self.assertEqual(frag2.content, "")


class TestStackamoleXBlock(TestCase):
    """
    Basic unit tests for the Stackamole XBlock.

    """
    def setUp(self):
        block_type = 'stackamole'
        key_store = DictKeyValueStore()
        field_data = KvsFieldData(key_store)
        runtime = WorkbenchRuntime()
        def_id = runtime.id_generator.create_definition(block_type)
        usage_id = runtime.id_generator.create_usage(def_id)
        scope_ids = ScopeIds('user', block_type, def_id, usage_id)

        self.block = StackamoleXBlock(runtime,
                                      field_data,
                                      scope_ids=scope_ids)

    def init_block(self, create_stack=True):
        # Block settings
        self.block.stack_template_path = "bogus_template_path"
        self.block.stack_user_name = "bogus_user"
        self.block.launch_timeout = None
        self.block.provider = ""
        self.block.providers = [
            {"name": "provider1",
             "capacity": 1,
             "template": "bogus_content",
             "environment": "bogus_content"},
            {"name": "provider2",
             "capacity": 2,
             "template": "bogus_content",
             "environment": "bogus_content"},
            {"name": "provider3",
             "capacity": 0,
             "template": "bogus_content",
             "environment": "bogus_content"}
        ]
        self.block.ports = [
            {"name": "server1", "number": 3389},
            {"name": "server2", "number": 3390}
        ]
        self.block.hook_events = {
            "suspend": True,
            "resume": True,
            "delete": True
        }
        self.block.tests = ["bogus_test"]

        # Set on student view
        self.block.stack_name = "bogus_stack"

        # Clear database
        Stack.objects.all().delete()

        # Create stack
        if create_stack:
            self.create_stack()

    def create_stack(self):
        course_id, student_id = self.block.get_block_ids()
        settings = get_xblock_settings()
        user = User.objects.create_user(
            "fake_user",
            "user@example.com",
            "password"
        )
        AnonymousUserId.objects.create(
            user=user,
            anonymous_user_id=student_id)

        return self.block.create_stack(settings, course_id, student_id)

    def update_stack(self, data):
        course_id, student_id = self.block.get_block_ids()
        stack = Stack.objects.get(
            student_id=student_id,
            course_id=course_id,
            name=self.block.stack_name
        )
        update_stack_fields(stack, data)
        stack.save(update_fields=list(data.keys()))

    def get_stack(self, prop=None):
        course_id, student_id = self.block.get_block_ids()
        return get_stack(self.block.stack_name, course_id, student_id, prop)

    def call_handler(self,
                     handler_name,
                     data=None,
                     expect_json=True,
                     method='POST'):
        response = self.block.handle(handler_name,
                                     make_request(data, method=method))
        if expect_json:
            self.assertEqual(response.status_code, 200)
            # json.loads() is smart enough to grok both bytes and str
            # from Python 3.6 forward. However in Python 3.5 (Ubuntu
            # Xenial), we must pass json.loads() a str, as it will
            # choke on bytes.
            if isinstance(response.body, bytes):
                return json.loads(response.body.decode('utf-8'))
            else:
                return json.loads(response.body)
        return response

    def test_allow_reset_default(self):
        # the reset button is enabled by default
        self.assertEqual(self.block.allow_reset, True)

    def test_get_launch_timeout(self):
        self.init_block()
        settings = get_xblock_settings()
        self.assertEqual(self.block.get_launch_timeout(settings),
                         DEFAULT_SETTINGS["launch_timeout"])
        self.block.launch_timeout = 1800
        self.assertEqual(self.block.get_launch_timeout(settings),
                         self.block.launch_timeout)

    def test_create_stack_fails_if_template_not_provided(self):
        self.init_block(False)
        self.block.stack_template_path = None
        self.block.providers[0]["template"] = None
        with self.assertRaises(Exception):
            self.create_stack()

    def test_create_stack_fails_if_fallback_template_not_provided(self):
        self.init_block(False)
        self.block.stack_template_path = None
        self.block.providers = []
        self.block.provider = "bogus"
        with self.assertRaises(Exception):
            self.create_stack()

    def test_create_stack_with_no_per_provider_template(self):
        self.init_block(False)
        self.block.providers = [{
            "name": "provider1",
            "capacity": 1,
            "environment": "bogus_content"
        }]
        self.create_stack()
        stack = self.get_stack()
        self.assertEqual(stack.providers[0]["template"],
                         self.block.stack_template_path)

    def test_create_stack_with_deprecated_provider(self):
        self.init_block(False)
        self.block.providers = []
        self.block.provider = "deprecated"
        self.create_stack()
        stack = self.get_stack()
        self.assertEqual(stack.providers[0]["template"],
                         self.block.stack_template_path)

    def test_create_stack_with_default_provider(self):
        self.init_block(False)
        self.block.providers = []
        providers = {"providers": {"default": {}}}
        with patch.dict(DEFAULT_SETTINGS, providers):
            self.create_stack()
        stack = self.get_stack()
        self.assertEqual(stack.providers[0]["name"], "default")

    def test_create_stack_without_default_provider(self):
        self.init_block(False)
        self.block.providers = []
        providers = {"providers": {"notdefault": {}}}
        with patch.dict(DEFAULT_SETTINGS, providers):
            self.create_stack()
        stack = self.get_stack()
        self.assertEqual(stack.providers[0]["name"], "notdefault")

    def test_create_stack_without_providers(self):
        self.init_block(False)
        self.block.providers = []
        providers = {"providers": {}}
        with patch.dict(DEFAULT_SETTINGS, providers):
            with self.assertRaises(Exception):
                self.create_stack()

    def test_create_stack_with_default_delete_age(self):
        self.init_block(False)
        delete_age = DEFAULT_SETTINGS["delete_age"] * 86400
        self.assertEqual(self.block.delete_age, None)
        self.create_stack()
        stack = self.get_stack()
        self.assertEqual(stack.delete_age, delete_age)

    def test_create_stack_override_default_delete_age(self):
        self.init_block(False)
        delete_age = 3600
        self.block.delete_age = delete_age
        self.create_stack()
        stack = self.get_stack()
        self.assertEqual(stack.delete_age, delete_age)

    def test_get_user_stack_status_first(self):
        self.init_block(False)
        stack = self.create_stack()

        mock_result = Mock()
        mock_result.id = "bogus_task_id"
        mock_result.ready.return_value = False
        mock_launch_stack_task = Mock(return_value=mock_result)

        with patch.multiple(
                self.block,
                launch_stack_task=mock_launch_stack_task):
            data = {
                "initialize": True,
                "reset": False
            }
            response = self.call_handler("get_user_stack_status", data)

        mock_launch_stack_task.assert_called_with(
            get_xblock_settings(),
            {"stack_id": stack.id,
             "reset": False,
             "learner_id": stack.learner.id,
             "stack_key_type": ""}
        )
        self.assertEqual(response["status"], "LAUNCH_PENDING")

    def test_get_user_stack_status_resume(self):
        self.init_block()
        self.update_stack({"status": "SUSPEND_COMPLETE"})

        mock_result = Mock()
        mock_result.id = 'bogus_task_id'
        mock_result.ready.return_value = False
        mock_launch_stack_task = Mock(return_value=mock_result)

        with patch.multiple(
                self.block,
                launch_stack_task=mock_launch_stack_task):
            data = {
                "initialize": True,
                "reset": False
            }
            response = self.call_handler("get_user_stack_status", data)

        self.assertTrue(mock_launch_stack_task.called)
        self.assertEqual(response["status"], "LAUNCH_PENDING")

    def test_get_user_stack_status_delete(self):
        self.init_block()
        self.update_stack({"status": "DELETE_COMPLETE"})

        mock_result = Mock()
        mock_result.id = 'bogus_task_id'
        mock_result.ready.return_value = False
        mock_launch_stack_task = Mock(return_value=mock_result)

        with patch.multiple(
                self.block,
                launch_stack_task=mock_launch_stack_task):
            data = {
                "initialize": True,
                "reset": False
            }
            response = self.call_handler("get_user_stack_status", data)

        self.assertTrue(mock_launch_stack_task.called)
        self.assertEqual(response["status"], "LAUNCH_PENDING")

    def test_get_user_stack_status_launch_failure(self):
        self.init_block()

        mock_result = Mock()
        mock_result.id = "bogus_task_id"
        mock_result.ready.return_value = True
        mock_result.successful.return_value = False
        mock_launch_stack_task = Mock(return_value=mock_result)

        with patch.multiple(
                self.block,
                launch_stack_task=mock_launch_stack_task):
            data = {
                "initialize": True,
                "reset": False
            }
            response = self.call_handler("get_user_stack_status", data)

        self.assertTrue(mock_launch_stack_task.called)
        self.assertEqual(response["status"], "LAUNCH_ERROR")

    def test_get_user_stack_status_up(self):
        # Initialize block
        self.init_block()
        self.update_stack({"status": "CREATE_COMPLETE"})

        # Async result mock
        mock_launch_stack_task = Mock()

        with patch.multiple(
                self.block,
                launch_stack_task=mock_launch_stack_task):
            data = {
                "initialize": True,
                "reset": False
            }
            response = self.call_handler("get_user_stack_status", data)

        self.assertFalse(mock_launch_stack_task.called)
        self.assertEqual(response["status"], "CREATE_COMPLETE")

    def test_get_user_stack_status_up_reset(self):
        self.init_block()
        self.update_stack({"status": "RESUME_COMPLETE"})

        mock_result = Mock()
        mock_result.id = 'bogus_task_id'
        mock_result.ready.return_value = False
        mock_launch_stack_task = Mock(return_value=mock_result)

        with patch.multiple(
                self.block,
                launch_stack_task=mock_launch_stack_task):
            data = {
                "initialize": True,
                "reset": True
            }
            response = self.call_handler("get_user_stack_status", data)

        self.assertTrue(mock_launch_stack_task.called)
        self.assertEqual(response["status"], "LAUNCH_PENDING")

    def test_get_user_stack_status_up_reset_failure(self):
        self.init_block()
        self.update_stack({"status": "RESUME_COMPLETE"})

        mock_result = Mock()
        mock_result.id = 'bogus_task_id'
        mock_result.ready.return_value = True
        mock_result.successful.return_value = False
        mock_launch_stack_task = Mock(return_value=mock_result)

        with patch.multiple(
                self.block,
                launch_stack_task=mock_launch_stack_task):
            data = {
                "initialize": True,
                "reset": True
            }
            response = self.call_handler("get_user_stack_status", data)

        self.assertTrue(mock_launch_stack_task.called)
        self.assertEqual(response["status"], "LAUNCH_ERROR")

    def test_get_user_stack_status_launch_pending(self):
        self.init_block()
        self.update_stack({
            "status": "LAUNCH_PENDING",
            "launch_task_id": "bogus_task_id"
        })

        mock_result = Mock()
        mock_result.id = "bogus_task_id"
        mock_result.ready.return_value = False
        mock_launch_stack_task_result = Mock(return_value=mock_result)

        with patch.multiple(
                self.block,
                launch_stack_task_result=mock_launch_stack_task_result):
            data = {
                "initialize": False,
                "reset": False
            }
            response = self.call_handler("get_user_stack_status", data)

        self.assertTrue(mock_launch_stack_task_result.called)
        self.assertEqual(response["status"], "LAUNCH_PENDING")

    def test_get_user_stack_status_launch_pending_failure(self):
        self.init_block()
        self.update_stack({
            "status": "LAUNCH_PENDING",
            "launch_task_id": "bogus_task_id"
        })

        mock_result = Mock()
        mock_result.id = "bogus_task_id"
        mock_result.ready.return_value = True
        mock_result.successful.return_value = False
        mock_launch_stack_task_result = Mock(return_value=mock_result)

        with patch.multiple(
                self.block,
                launch_stack_task_result=mock_launch_stack_task_result):
            data = {
                "initialize": False,
                "reset": False
            }
            response = self.call_handler("get_user_stack_status", data)

        self.assertTrue(mock_launch_stack_task_result.called)
        self.assertEqual(response["status"], "LAUNCH_ERROR")

    def test_get_user_stack_status_launch_pending_timeout(self):
        self.init_block()
        self.update_stack({
            "status": "LAUNCH_PENDING",
            "launch_task_id": "bogus_task_id"
        })

        mock_result = Mock()
        mock_result.id = "bogus_task_id"
        mock_result.ready.return_value = False
        mock_launch_stack_task_result = Mock(return_value=mock_result)

        self.block.launch_timeout = -1
        with patch.multiple(
                self.block,
                launch_stack_task_result=mock_launch_stack_task_result):
            data = {
                "initialize": False,
                "reset": False
            }
            response = self.call_handler("get_user_stack_status", data)

        self.assertTrue(mock_launch_stack_task_result.called)
        self.assertEqual(response["status"], "LAUNCH_ERROR")

    def test_get_user_stack_status_launch_pending_timeout_initialize(self):
        self.init_block()
        self.update_stack({
            "status": "LAUNCH_PENDING",
            "launch_task_id": "bogus_task_id"
        })

        mock_result = Mock()
        mock_result.id = "bogus_task_id"
        mock_result.ready.return_value = False
        mock_launch_stack_task_result = Mock(return_value=mock_result)
        mock_launch_stack_task = Mock(return_value=mock_result)

        self.block.launch_timeout = -1
        with patch.multiple(
                self.block,
                launch_stack_task=mock_launch_stack_task,
                launch_stack_task_result=mock_launch_stack_task_result):
            data = {
                "initialize": True,
                "reset": False
            }
            response = self.call_handler("get_user_stack_status", data)

        self.assertTrue(mock_launch_stack_task_result.called)
        self.assertTrue(mock_launch_stack_task.called)
        self.assertEqual(response["status"], "LAUNCH_PENDING")

    def test_get_user_stack_status_launch_pending_timeout_reset(self):
        self.init_block()
        self.update_stack({
            "status": "LAUNCH_PENDING",
            "launch_task_id": "bogus_task_id"
        })

        mock_result = Mock()
        mock_result.id = "bogus_task_id"
        mock_result.ready.return_value = False
        mock_launch_stack_task_result = Mock(return_value=mock_result)
        mock_launch_stack_task = Mock(return_value=mock_result)

        self.block.launch_timeout = -1
        with patch.multiple(
                self.block,
                launch_stack_task=mock_launch_stack_task,
                launch_stack_task_result=mock_launch_stack_task_result):
            data = {
                "initialize": False,
                "reset": True
            }
            response = self.call_handler("get_user_stack_status", data)

        self.assertTrue(mock_launch_stack_task_result.called)
        self.assertTrue(mock_launch_stack_task.called)
        self.assertEqual(response["status"], "LAUNCH_PENDING")

    def test_get_user_stack_status_launch_pending_timeout_reset_failure(self):
        self.init_block()
        self.update_stack({
            "status": "LAUNCH_PENDING",
            "launch_task_id": "bogus_task_id"
        })

        mock_result = Mock()
        mock_result.id = "bogus_task_id"
        mock_result.ready.side_effect = [False, True]
        mock_result.successful.return_value = False
        mock_launch_stack_task_result = Mock(return_value=mock_result)
        mock_launch_stack_task = Mock(return_value=mock_result)

        self.block.launch_timeout = -1
        with patch.multiple(
                self.block,
                launch_stack_task=mock_launch_stack_task,
                launch_stack_task_result=mock_launch_stack_task_result):
            data = {
                "initialize": False,
                "reset": True
            }
            response = self.call_handler("get_user_stack_status", data)

        self.assertTrue(mock_launch_stack_task_result.called)
        self.assertTrue(mock_launch_stack_task.called)
        self.assertEqual(response["status"], "LAUNCH_ERROR")

    def test_get_user_stack_status_pending(self):
        self.init_block()
        self.update_stack({"status": "SUSPEND_PENDING"})
        mock_launch_stack_task = Mock()

        with patch.multiple(
                self.block,
                launch_stack_task=mock_launch_stack_task):
            data = {
                "initialize": True,
                "reset": True
            }
            response = self.call_handler("get_user_stack_status", data)

        self.assertFalse(mock_launch_stack_task.called)
        self.assertEqual(response["status"], "SUSPEND_PENDING")

    def test_get_user_stack_status_initialize(self):
        self.init_block()
        self.update_stack({"status": "RESUME_FAILED"})

        mock_result = Mock()
        mock_result.id = 'bogus_task_id'
        mock_result.ready.return_value = False
        mock_launch_stack_task = Mock(return_value=mock_result)

        with patch.multiple(
                self.block,
                launch_stack_task=mock_launch_stack_task):
            data = {
                "initialize": True,
                "reset": False
            }
            response = self.call_handler("get_user_stack_status", data)

        self.assertTrue(mock_launch_stack_task.called)
        self.assertEqual(response["status"], "LAUNCH_PENDING")

    def test_get_user_stack_status_reset(self):
        self.init_block()
        self.update_stack({"status": "RESUME_FAILED"})

        mock_result = Mock()
        mock_result.id = 'bogus_task_id'
        mock_result.ready.return_value = False
        mock_launch_stack_task = Mock(return_value=mock_result)

        with patch.multiple(
                self.block,
                launch_stack_task=mock_launch_stack_task):
            data = {
                "initialize": False,
                "reset": True
            }
            response = self.call_handler("get_user_stack_status", data)

        self.assertTrue(mock_launch_stack_task.called)
        self.assertEqual(response["status"], "LAUNCH_PENDING")

    def test_get_user_stack_status_reset_failure(self):
        self.init_block()
        self.update_stack({"status": "RESUME_FAILED"})

        mock_result = Mock()
        mock_result.id = 'bogus_task_id'
        mock_result.ready.return_value = True
        mock_result.successful.return_value = False
        mock_launch_stack_task = Mock(return_value=mock_result)

        with patch.multiple(
                self.block,
                launch_stack_task=mock_launch_stack_task):
            data = {
                "initialize": True,
                "reset": True
            }
            response = self.call_handler("get_user_stack_status", data)

        self.assertTrue(mock_launch_stack_task.called)
        self.assertEqual(response["status"], "LAUNCH_ERROR")

    def test_get_user_stack_status_failure(self):
        self.init_block()
        self.update_stack({"status": "RESUME_FAILED"})
        mock_launch_stack_task = Mock()

        with patch.multiple(
                self.block,
                launch_stack_task=mock_launch_stack_task):
            data = {
                "initialize": False,
                "reset": False
            }
            response = self.call_handler("get_user_stack_status", data)

        self.assertFalse(mock_launch_stack_task.called)
        self.assertEqual(response["status"], "RESUME_FAILED")

    def test_get_user_stack_status_long_error_message(self):
        self.init_block()
        self.update_stack({"status": "SUSPEND_COMPLETE"})

        long_error_message = (
            "Lorem ipsum dolor sit amet, consectetuer adipiscing elit. "
            "Aenean commodo ligula eget dolor. Aenean massa. Cum sociis"
            "natoque penatibus et magnis dis parturient montes, "
            "nascetur ridiculus mus. Donec quam felis, ultricies nec, "
            "pellentesque eu, pretium quis, sem. Nulla consequat massa "
            "quis enim. Donec pede justo, fringilla ve. ")
        mock_result = Mock()
        mock_result.id = 'bogus_task_id'
        mock_result.ready.return_value = True
        mock_result.successful.return_value = False
        mock_result.result = long_error_message
        mock_launch_stack_task = Mock(return_value=mock_result)

        with patch.multiple(
                self.block,
                launch_stack_task=mock_launch_stack_task):
            response = self.call_handler("get_user_stack_status", {})

        self.assertTrue(mock_launch_stack_task.called)
        self.assertEqual(response["status"], "LAUNCH_ERROR")
        # assert that the full error message was not set to the
        # error_msg field.
        self.assertNotEqual(response["error_msg"], long_error_message)
        # assert that the error message was shortened to fit 256 characters
        self.assertTrue(len(response["error_msg"]) <= 256)
        self.assertIn('[...]', response["error_msg"])

    def test_get_check_status(self):
        self.init_block()
        mock_result = Mock()
        mock_result.id = 'bogus_task_id'
        mock_result.ready.return_value = True
        mock_result.successful.return_value = True
        mock_result.result = {
            "status": 'CHECK_PROGRESS_COMPLETE',
            "pass": 1,
            "total": 1
        }
        with patch.object(self.block, 'check_progress_task') as mock_task:
            with patch.object(self.block.runtime, 'publish') as mock_publish:
                mock_task.return_value = mock_result
                result = self.call_handler("get_check_status", {})
                self.assertEqual(result, mock_result.result)
                self.assertTrue(mock_task.called)
                mock_publish.assert_called_once_with(
                    self.block,
                    'grade',
                    {'value': 1, 'max_value': 1, 'only_if_higher': None}
                )

    def test_get_check_status_doesnt_go_on_forever(self):
        self.init_block()
        mock_result = Mock()
        mock_result.ready.return_value = False
        check_timeout = 1

        with patch.multiple(self.block,
                            check_progress_task=DEFAULT,
                            check_progress_task_result=DEFAULT) as mocks:
            with patch.dict(DEFAULT_SETTINGS,
                            {'check_timeout': check_timeout}):
                mocks['check_progress_task'].return_value = mock_result
                mocks['check_progress_task_result'].return_value = mock_result
                result = self.call_handler("get_check_status", {})
                self.assertEqual(result['status'], 'CHECK_PROGRESS_PENDING')
                result = self.call_handler("get_check_status", {})
                self.assertEqual(result['status'], 'CHECK_PROGRESS_PENDING')
                time.sleep(check_timeout)
                result = self.call_handler("get_check_status", {})
                self.assertEqual(result['status'], 'ERROR')

    def test_set_score(self):
        self.init_block()
        self.assertEqual(self.block.score, None)

        new_score = {
            'raw_earned': 2,
            'raw_possible': 3
        }

        self.block.set_score(Score(
            raw_earned=new_score['raw_earned'],
            raw_possible=new_score['raw_possible']
        ))
        self.assertEqual(self.block.score, new_score)
        self.assertFalse(self.block.is_correct())

    def test_is_correct(self):
        self.init_block()
        self.assertFalse(self.block.is_correct())

        self.block.set_score(Score(
            raw_earned=1.0,
            raw_possible=1.0
        ))
        self.assertTrue(self.block.is_correct())

    def test_max_score(self):
        self.init_block()

        max_score = self.block.max_score()
        self.assertEqual(self.block.weight, max_score)

    def test_keepalive(self):
        self.init_block()
        self.call_handler("keepalive", data={})

    def test_get_stack_name_on_update(self):
        self.init_block()
        stack_name = self.block.stack_name
        self.block.stack_name = None
        self.assertIsNone(self.block.stack_name)

        self.block.get_stack_name = Mock()
        self.block.get_stack_name.return_value = stack_name

        self.block.update_stack(data={})
        self.block.get_stack_name.assert_called()
        self.assertIsNotNone(self.block.stack_name)
        self.assertEqual(self.block.stack_name, stack_name)

    def test_get_stack_name(self):
        course_id = Mock(course='course', run='run')
        student_id = 'student'
        self.block.get_block_ids = Mock(return_value=(course_id, student_id))
        stack_name = self.block.get_stack_name()
        self.assertEqual('course_run_student', stack_name)

    def test_get_suspend_timeout(self):
        self.init_block()
        self.assertEqual(self.block.get_suspend_timeout(),
                         DEFAULT_SETTINGS["suspend_timeout"])
        self.block.suspend_timeout = 1800
        self.assertEqual(self.block.get_suspend_timeout(),
                         self.block.suspend_timeout)

    def test_get_stack_name_replace_characters(self):
        course_id = Mock(course='course.name', run='run')
        student_id = 'student'
        self.block.get_block_ids = Mock(return_value=(course_id, student_id))
        stack_name = self.block.get_stack_name()
        self.assertEqual('course_name_run_student', stack_name)

    def test_xblock_export_to_separate_file(self):
        # setup
        self.init_block()
        self.block.url_name = 'fake_lab'
        self.block.category = 'stackamole'
        export_fs = OSFS('fake/course')
        self.block.runtime.export_fs = export_fs

        # create an empty node
        node = etree.Element('unknown')
        # assert that the node is empty, with a tag 'unknown'
        self.assertEqual(node.items(), [])
        self.assertEqual(node.tag, 'unknown')

        # run the export
        self.block.add_xml_to_node(node)

        # assert that the node now contains the xblock information
        self.assertNotEqual(node.items(), [])
        self.assertEqual(node.tag, 'stackamole')
        self.assertEqual(node.get('filename'), 'fake_lab')
        # the reset button is enabled by default
        self.assertEqual(node.get('allow_reset'), 'True')

        # assert that the exported file exists
        self.assertTrue(export_fs.exists('stackamole/fake_lab.xml'))
        export_content = export_fs.readtext('stackamole/fake_lab.xml')
        expected_content = textwrap.dedent("""\
    <stackamole>
      <hook_events suspend="True" resume="True" delete="True"/>
      <port name="server1" number="3389"/>
      <port name="server2" number="3390"/>
      <provider name="provider1" capacity="1" template="bogus_content" environment="bogus_content"/>
      <provider name="provider2" capacity="2" template="bogus_content" environment="bogus_content"/>
      <provider name="provider3" capacity="0" template="bogus_content" environment="bogus_content"/>
      <test><![CDATA[bogus_test]]></test>
    </stackamole>
        """) # noqa

        # assert that the exported file content is as expected
        self.assertEqual(export_content, expected_content)

        # clean up
        export_fs.remove('stackamole/fake_lab.xml')
        export_fs.removedir('stackamole')

    def test_xblock_export_allow_reset(self):
        # setup
        self.init_block()
        self.block.url_name = 'fake_lab'
        self.block.category = 'stackamole'
        export_fs = OSFS('fake/course')
        self.block.runtime.export_fs = export_fs

        # create an empty node
        node = etree.Element('unknown')

        # run the export
        self.block.add_xml_to_node(node)

        # assert that the exported node includes allow_reset, True by default
        self.assertEqual(node.get('allow_reset'), 'True')

        # disable the reset button and export again
        self.block.allow_reset = False
        node = etree.Element('unknown')
        self.block.add_xml_to_node(node)

        # assert that the exported node includes allow_reset set to False
        self.assertEqual(node.get('allow_reset'), 'False')

        # clean up
        export_fs.remove('stackamole/fake_lab.xml')
        export_fs.removedir('stackamole')

    def test_xblock_export_import_roundtrip_allow_reset(self):
        # setup
        self.init_block()
        self.block.url_name = ':block-fake+type@stackamole+block@lab1'
        self.block.category = 'stackamole'
        export_fs = OSFS('fake/course')
        self.block.runtime.export_fs = export_fs
        self.block.allow_reset = False

        # create an empty node and run the export
        node = etree.Element('unknown')
        self.block.add_xml_to_node(node)

        # run the import on the exported node
        block_type = 'stackamole'
        self.block.runtime.resources_fs = export_fs
        def_id = self.block.runtime.id_generator.create_definition(block_type)
        usage_id = self.block.runtime.id_generator.create_usage(def_id)
        scope_ids = ScopeIds('user', block_type, def_id, usage_id)

        fake_location = Mock()
        fake_location.block_id = ':block-fake+type@stackamole+block@lab1'
        self.block.runtime.id_generator = Mock()
        self.block.runtime.id_generator.create_definition = Mock(
            return_value=fake_location)

        block = self.block.parse_xml(
            node, self.block.runtime, scope_ids)

        # assert that the allow_reset value survives the roundtrip
        self.assertEqual(block.allow_reset, False)

        # clean up
        export_fs.remove(
            'stackamole/block-fake+type@stackamole+block@lab1.xml')
        export_fs.removedir('stackamole')

    def test_export_to_separate_file_no_provider_name(self):
        # setup
        self.init_block()
        self.block.providers[0].pop('name')
        self.block.url_name = 'fake_lab'
        self.block.category = 'stackamole'
        export_fs = OSFS('fake/course')
        self.block.runtime.export_fs = export_fs

        # create an empty node
        node = etree.Element('unknown')

        # assert that missing provider name raises KeyError
        with self.assertRaises(KeyError):
            self.block.add_xml_to_node(node)

    def test_export_to_separate_file_no_port_name(self):
        # setup
        self.init_block()
        self.block.ports[0].pop('name')
        self.block.url_name = 'fake_lab'
        self.block.category = 'stackamole'
        export_fs = OSFS('fake/course')
        self.block.runtime.export_fs = export_fs

        # create an empty node
        node = etree.Element('unknown')

        # assert that missing port name raises KeyError
        with self.assertRaises(KeyError):
            self.block.add_xml_to_node(node)

    def test_export_to_separate_file_no_port_number(self):
        # setup
        self.init_block()
        self.block.ports[0].pop('number')
        self.block.url_name = 'fake_lab'
        self.block.category = 'stackamole'
        export_fs = OSFS('fake/course')
        self.block.runtime.export_fs = export_fs

        # create an empty node
        node = etree.Element('unknown')

        # assert that missing port number raises KeyError
        with self.assertRaises(KeyError):
            self.block.add_xml_to_node(node)

    def test_xblock_export_no_provider_capacity(self):
        # setup
        self.init_block()
        self.block.providers[0].pop('capacity')
        self.block.url_name = 'fake_lab'
        self.block.category = 'stackamole'
        export_fs = OSFS('fake/course')
        self.block.runtime.export_fs = export_fs

        # create an empty node
        node = etree.Element('unknown')

        # run the export
        self.block.add_xml_to_node(node)

        # assert that the exported file exists
        self.assertTrue(export_fs.exists('stackamole/fake_lab.xml'))
        export_content = export_fs.readtext('stackamole/fake_lab.xml')
        expected_content = textwrap.dedent("""\
    <stackamole>
      <hook_events suspend="True" resume="True" delete="True"/>
      <port name="server1" number="3389"/>
      <port name="server2" number="3390"/>
      <provider name="provider1" capacity="-1" template="bogus_content" environment="bogus_content"/>
      <provider name="provider2" capacity="2" template="bogus_content" environment="bogus_content"/>
      <provider name="provider3" capacity="0" template="bogus_content" environment="bogus_content"/>
      <test><![CDATA[bogus_test]]></test>
    </stackamole>
        """) # noqa

        # assert that the exported file content is as expected and a missing
        # provider capacity value will be set to "-1" (unlimited)
        self.assertEqual(export_content, expected_content)

        # clean up
        export_fs.remove('stackamole/fake_lab.xml')
        export_fs.removedir('stackamole')

    def test_libary_save(self):
        # setup
        self.init_block()
        self.block.url_name = 'fake_lab'
        self.block.category = 'stackamole'
        self.block.scope_ids = self.block.scope_ids._replace(
            usage_id=LibraryUsageLocatorV2.from_string(
                "lb:org:lib:stackamole:test"))

        # create an empty node
        node = etree.Element('unknown')

        # assert that the node is empty, with a tag 'unknown'
        self.assertEqual(node.items(), [])
        self.assertEqual(node.tag, 'unknown')

        # run the export
        self.block.add_xml_to_node(node)

        # assert that the node now contains the xblock information
        self.assertNotEqual(node.items(), [])
        self.assertEqual(node.tag, 'stackamole')

    def test_parse_xblock_from_separate_file(self):
        block_type = 'stackamole'
        block_id = 'fake_lab_1'

        node = etree.Element(block_type)
        node.set('filename', block_id)

        self.block.runtime.resources_fs = OSFS('tests/resources/course')
        def_id = self.block.runtime.id_generator.create_definition(block_type)
        usage_id = self.block.runtime.id_generator.create_usage(def_id)
        scope_ids = ScopeIds('user', block_type, def_id, usage_id)

        fake_location = Mock()
        fake_location.block_id = block_id
        self.block.runtime.id_generator = Mock()
        self.block.runtime.id_generator.create_definition = Mock(
            return_value=fake_location)

        # run
        block = self.block.parse_xml(
            node, self.block.runtime, scope_ids)

        # assertions
        self.assertIsInstance(block, StackamoleXBlock)
        self.assertEqual(len(block.providers), 3)
        self.assertEqual(block.providers[0]["name"], "provider1")
        self.assertEqual(block.providers[0]["capacity"], 1)
        self.assertEqual(block.providers[0]["template"], "bogus_content")
        self.assertEqual(block.providers[0]["environment"], "bogus_content")
        self.assertEqual(block.providers[1]["template"], "bogus_content")
        self.assertEqual(block.providers[1]["capacity"], 2)
        self.assertEqual(block.providers[2]["name"], "provider3")
        self.assertEqual(block.providers[2]["capacity"], 0)
        self.assertEqual(len(block.ports), 2)
        self.assertEqual(block.ports[0]["number"], 3389)
        self.assertEqual(block.ports[1]["name"], "server2")
        self.assertEqual(len(block.tests), 1)
        self.assertEqual(block.tests[0], "bogus_test")
        self.assertEqual(
            block.hook_events,
            {"suspend": True, "resume": True, "delete": True})

    def test_parse_xblock_no_filename(self):
        block_type = 'stackamole'

        node = etree.Element(block_type)
        node.set('read_only', 'true')
        node.set('display_name', 'Fake Lab')
        node.set('allow_reset', 'false')
        node.append(etree.Comment(text="Fake Comment 123"))

        self.block.runtime.resources_fs = Mock()
        def_id = self.block.runtime.id_generator.create_definition(block_type)
        usage_id = self.block.runtime.id_generator.create_usage(def_id)
        scope_ids = ScopeIds('user', block_type, def_id, usage_id)

        block = self.block.parse_xml(
            node, self.block.runtime, scope_ids)

        # assert that since no 'filename' attribute is present,
        # we don't attempt to open any files.
        self.block.runtime.resources_fs.assert_not_called()

        # assert that the imported xblock has no hook_events,
        # ports, providers or tests.
        self.assertEqual(block.hook_events, None)
        self.assertEqual(block.ports, [])
        self.assertEqual(block.providers, [])
        self.assertEqual(block.tests, [])

        # assert that node attributes are still imported as xblock fields.
        self.assertEqual(block.read_only, True)
        self.assertEqual(block.display_name, 'Fake Lab')
        self.assertEqual(block.allow_reset, False)

        # assert that default values are present
        self.assertEqual(block.progress_check_label, 'Check Progress')
        self.assertEqual(block.stack_protocol, 'ssh')

    def test_parse_xblock_missing_capacity(self):
        block_type = 'stackamole'
        block_id = 'fake_lab_no_provider_capacity'

        node = etree.Element(block_type)
        node.set('filename', block_id)

        self.block.runtime.resources_fs = OSFS('tests/resources/course')
        def_id = self.block.runtime.id_generator.create_definition(block_type)
        usage_id = self.block.runtime.id_generator.create_usage(def_id)

        fake_location = Mock()
        fake_location.block_id = block_id
        self.block.runtime.id_generator = Mock()
        self.block.runtime.id_generator.create_definition = Mock(
            return_value=fake_location)

        scope_ids = ScopeIds('user', block_type, def_id, usage_id)
        block = self.block.parse_xml(
            node, self.block.runtime, scope_ids)

        # assert that a missing capacity will result on it being set to -1
        self.assertEqual(len(block.providers), 3)
        self.assertEqual(block.providers[0]['capacity'], -1)
        self.assertEqual(block.providers[1]['capacity'], -1)
        self.assertEqual(block.providers[2]['capacity'], -1)

    def test_parse_xblock_missing_provider_name(self):
        block_type = 'stackamole'
        block_id = 'fake_lab_no_provider_name'

        node = etree.Element(block_type)
        node.set('filename', block_id)

        self.block.runtime.resources_fs = OSFS('tests/resources/course')
        def_id = self.block.runtime.id_generator.create_definition(block_type)
        usage_id = self.block.runtime.id_generator.create_usage(def_id)

        fake_location = Mock()
        fake_location.block_id = block_id
        self.block.runtime.id_generator = Mock()
        self.block.runtime.id_generator.create_definition = Mock(
            return_value=fake_location)

        scope_ids = ScopeIds('user', block_type, def_id, usage_id)

        # assert that missing provider name raises KeyError
        with self.assertRaises(KeyError):
            self.block.parse_xml(
                node, self.block.runtime, scope_ids)

    def test_parse_xblock_missing_port_name(self):
        block_type = 'stackamole'
        block_id = 'fake_lab_no_port_name'

        node = etree.Element(block_type)
        node.set('filename', block_id)

        self.block.runtime.resources_fs = OSFS('tests/resources/course')
        def_id = self.block.runtime.id_generator.create_definition(block_type)
        usage_id = self.block.runtime.id_generator.create_usage(def_id)

        fake_location = Mock()
        fake_location.block_id = block_id
        self.block.runtime.id_generator = Mock()
        self.block.runtime.id_generator.create_definition = Mock(
            return_value=fake_location)

        scope_ids = ScopeIds('user', block_type, def_id, usage_id)

        # assert that missing port name raises KeyError
        with self.assertRaises(KeyError):
            self.block.parse_xml(
                node, self.block.runtime, scope_ids)

    def test_parse_xblock_missing_port_number(self):
        block_type = 'stackamole'
        block_id = 'fake_lab_no_port_number'

        node = etree.Element(block_type)
        node.set('filename', block_id)

        self.block.runtime.resources_fs = OSFS('tests/resources/course')
        def_id = self.block.runtime.id_generator.create_definition(block_type)
        usage_id = self.block.runtime.id_generator.create_usage(def_id)

        fake_location = Mock()
        fake_location.block_id = block_id
        self.block.runtime.id_generator = Mock()
        self.block.runtime.id_generator.create_definition = Mock(
            return_value=fake_location)

        scope_ids = ScopeIds('user', block_type, def_id, usage_id)

        # assert that missing port number raises KeyError
        with self.assertRaises(KeyError):
            self.block.parse_xml(
                node, self.block.runtime, scope_ids)

    def test_parse_xblock_hook_events_1(self):
        block_type = 'stackamole'
        block_id = 'fake_lab_hook_events_1'

        node = etree.Element(block_type)
        node.set('filename', block_id)

        self.block.runtime.resources_fs = OSFS('tests/resources/course')
        def_id = self.block.runtime.id_generator.create_definition(block_type)
        usage_id = self.block.runtime.id_generator.create_usage(def_id)

        fake_location = Mock()
        fake_location.block_id = block_id
        self.block.runtime.id_generator = Mock()
        self.block.runtime.id_generator.create_definition = Mock(
            return_value=fake_location)

        scope_ids = ScopeIds('user', block_type, def_id, usage_id)
        block = self.block.parse_xml(
            node, self.block.runtime, scope_ids)

        # assert that all three definitions will result in being set to True
        self.assertEqual(block.hook_events['suspend'], True)
        self.assertEqual(block.hook_events['resume'], True)
        self.assertEqual(block.hook_events['delete'], True)

    def test_parse_xblock_hook_events_2(self):
        block_type = 'stackamole'
        block_id = 'fake_lab_hook_events_2'

        node = etree.Element(block_type)
        node.set('filename', block_id)

        self.block.runtime.resources_fs = OSFS('tests/resources/course')
        def_id = self.block.runtime.id_generator.create_definition(block_type)
        usage_id = self.block.runtime.id_generator.create_usage(def_id)

        fake_location = Mock()
        fake_location.block_id = block_id
        self.block.runtime.id_generator = Mock()
        self.block.runtime.id_generator.create_definition = Mock(
            return_value=fake_location)

        scope_ids = ScopeIds('user', block_type, def_id, usage_id)
        block = self.block.parse_xml(
            node, self.block.runtime, scope_ids)

        # assert that 'false' and 'False' will both be set as False,
        # an undefined attribute ('delete') will default to True
        self.assertEqual(block.hook_events['suspend'], False)
        self.assertEqual(block.hook_events['resume'], False)
        self.assertEqual(block.hook_events['delete'], True)

    def test_parse_xblock_lab_2(self):
        block_type = 'stackamole'
        block_id = 'fake_lab_2'

        node = etree.Element(block_type)
        node.set('filename', block_id)

        self.block.runtime.resources_fs = OSFS('tests/resources/course')
        def_id = self.block.runtime.id_generator.create_definition(block_type)
        usage_id = self.block.runtime.id_generator.create_usage(def_id)
        scope_ids = ScopeIds('user', block_type, def_id, usage_id)

        fake_location = Mock()
        fake_location.block_id = block_id
        self.block.runtime.id_generator = Mock()
        self.block.runtime.id_generator.create_definition = Mock(
            return_value=fake_location)

        # run
        block = self.block.parse_xml(
            node, self.block.runtime, scope_ids)

        # assertions
        self.assertIsInstance(block, StackamoleXBlock)
        self.assertEqual(len(block.providers), 2)
        self.assertEqual(block.providers[0]["name"], "provider1")
        self.assertEqual(block.providers[0]["capacity"], 1)
        self.assertEqual(block.providers[0]["template"], "bogus_content")
        self.assertEqual(block.providers[0]["environment"], "bogus_content")
        self.assertEqual(block.providers[1]["name"], "provider2")
        self.assertEqual(block.providers[1]["capacity"], 10)
        self.assertEqual(len(block.ports), 1)
        self.assertEqual(block.ports[0]["number"], 3389)
        self.assertEqual(block.ports[0]["name"], "server1")
        self.assertEqual(block.tests[0], "bogus_test")
        self.assertEqual(block.tests[0], "bogus_test")

        # assert that template and environment are not mandatory
        self.assertNotIn("template", block.providers[1])
        self.assertNotIn("environment", block.providers[1])

    def test_full_round_import_export(self):
        # import xblock from fake_lab_1.xml
        # setup
        block_type = 'stackamole'
        block_id = 'fake_lab_1'
        resources_fs = OSFS('tests/resources/course')
        self.block.runtime.resources_fs = resources_fs
        def_id = self.block.runtime.id_generator.create_definition(block_type)
        usage_id = self.block.runtime.id_generator.create_usage(def_id)
        scope_ids = ScopeIds('user', block_type, def_id, usage_id)
        fake_location = Mock()
        fake_location.block_id = block_id
        self.block.runtime.id_generator = Mock()
        self.block.runtime.id_generator.create_definition = Mock(
            return_value=fake_location)

        # create the stackamole node
        stackamole_node = etree.Element(block_type)
        stackamole_node.set('filename', block_id)
        stackamole_node.set('stack_user_name', 'training')

        # run the import
        block = self.block.parse_xml(
            stackamole_node, self.block.runtime, scope_ids)

        # export the xblock to fake_lab.xml
        # setup
        block.url_name = 'fake_lab'
        block.category = 'stackamole'
        export_fs = OSFS('fake/course')
        block.runtime.export_fs = export_fs

        # create an empty node
        node = etree.Element('unknown')

        # run the export
        block.add_xml_to_node(node)

        # assert that the node has the stack_user_name attribute set on import
        self.assertEqual(node.get('stack_user_name'), 'training')

        # read the exported file content
        export_content = export_fs.readtext('stackamole/fake_lab.xml')
        # read the imported file content
        resource_content = resources_fs.readtext(
            'stackamole/fake_lab_1.xml')

        # assert that exported content is identical to what was imported
        self.assertEqual(
            textwrap.dedent(export_content),
            textwrap.dedent(resource_content))

        # clean up
        export_fs.remove('stackamole/fake_lab.xml')
        export_fs.removedir('stackamole')

    def test_full_round_import_export_2(self):
        # import xblock from fake_lab_2.xml
        # setup
        block_type = 'stackamole'
        block_id = 'fake_lab_2'
        resources_fs = OSFS('tests/resources/course')
        self.block.runtime.resources_fs = resources_fs
        def_id = self.block.runtime.id_generator.create_definition(block_type)
        usage_id = self.block.runtime.id_generator.create_usage(def_id)
        scope_ids = ScopeIds('user', block_type, def_id, usage_id)
        fake_location = Mock()
        fake_location.block_id = block_id
        self.block.runtime.id_generator = Mock()
        self.block.runtime.id_generator.create_definition = Mock(
            return_value=fake_location)

        # create the stackamole node
        stackamole_node = etree.Element(block_type)
        stackamole_node.set('filename', block_id)
        stackamole_node.set('stack_user_name', 'training')

        # run the import
        block = self.block.parse_xml(
            stackamole_node, self.block.runtime, scope_ids)

        # export the xblock to fake_lab.xml
        # setup
        block.url_name = 'fake_lab'
        block.category = 'stackamole'
        export_fs = OSFS('fake/course')
        block.runtime.export_fs = export_fs

        # create an empty node
        node = etree.Element('unknown')

        # run the export
        block.add_xml_to_node(node)

        # assert that the node has the stack_user_name attribute set on import
        self.assertEqual(node.get('stack_user_name'), 'training')

        # read the exported file content
        export_content = export_fs.readtext('stackamole/fake_lab.xml')
        # read the imported file content
        resource_content = resources_fs.readtext(
            'stackamole/fake_lab_2.xml')

        # assert that exported content is identical to what was imported
        self.assertEqual(
            textwrap.dedent(export_content),
            textwrap.dedent(resource_content))

        # clean up
        export_fs.remove('stackamole/fake_lab.xml')
        export_fs.removedir('stackamole')

    def test_export_import_export(self):
        # Test that two exported files are identical
        # if the same file is imported (while unmodified)
        # before the second export.

        export_location = 'fake/course'

        # set up an xblock and export to fake_lab_1.xml
        self.init_block()
        self.block.url_name = 'fake_lab_1'
        self.block.category = 'stackamole'
        export_fs = OSFS(export_location)
        self.block.runtime.export_fs = export_fs

        # create an empty node
        node = etree.Element('unknown')
        # assert that the node is empty, with a tag 'unknown'
        self.assertEqual(node.items(), [])
        self.assertEqual(node.tag, 'unknown')

        # run the export
        self.block.add_xml_to_node(node)

        # assert that the exported file exists and read the content
        self.assertTrue(export_fs.exists('stackamole/fake_lab_1.xml'))
        export_content_1 = export_fs.readtext('stackamole/fake_lab_1.xml')

        # import the exported file from export location
        block_type = 'stackamole'
        block_id = 'fake_lab_1'
        resources_fs = OSFS(export_location)
        self.block.runtime.resources_fs = resources_fs
        def_id = self.block.runtime.id_generator.create_definition(block_type)
        usage_id = self.block.runtime.id_generator.create_usage(def_id)
        scope_ids = ScopeIds('user', block_type, def_id, usage_id)
        fake_location = Mock()
        fake_location.block_id = block_id
        self.block.runtime.id_generator = Mock()
        self.block.runtime.id_generator.create_definition = Mock(
            return_value=fake_location)

        # create the stackamole node
        stackamole_node = etree.Element(block_type)
        stackamole_node.set('filename', block_id)
        stackamole_node.set('stack_user_name', 'training')

        # run the import
        block = self.block.parse_xml(
            stackamole_node, self.block.runtime, scope_ids)

        # export the imported xblock to fake_lab_2.xml
        block.url_name = 'fake_lab_2'
        block.category = 'stackamole'
        export_fs = OSFS(export_location)
        block.runtime.export_fs = export_fs

        # create an empty node
        node = etree.Element('unknown')

        # run the export
        block.add_xml_to_node(node)

        # assert that the exported file exists and read the content
        self.assertTrue(export_fs.exists('stackamole/fake_lab_2.xml'))
        export_content_2 = export_fs.readtext('stackamole/fake_lab_2.xml')

        # assert that the content of both exported files is identical
        self.assertEqual(
            textwrap.dedent(export_content_1),
            textwrap.dedent(export_content_2))

        # clean up
        export_fs.remove('stackamole/fake_lab_1.xml')
        export_fs.remove('stackamole/fake_lab_2.xml')
        export_fs.removedir('stackamole')

    def test_get_text_js_return_path(self):
        with patch('django.utils.translation.get_language',
                   return_value='es-419'):
            mock_i18n_service = Mock()
            self.block.runtime.service = Mock(return_value=mock_i18n_service)
            self.block.get_js_urls()
            mock_i18n_service.get_javascript_i18n_catalog_url.\
                assert_called_once_with(self.block)

    def test_get_text_js_return_none(self):
        with patch('django.utils.translation.get_language',
                   return_value='ar'):
            # ar is not in our SUPPORTED_LANGUAGES list
            js_urls = self.block.get_js_urls()
            self.assertNotIn('i18n_js_url', js_urls)

    def test_launch_new_window(self):
        self.init_block()

        with patch('webob.Request') as request:
            request.cookies = Mock()
            request.cookies = {
                'edxloggedin': 'true',
                'sessionid': 'fake_sessionid',
                'csrftoken': 'fake_csrf_token'}
            response = self.block.launch_new_window(request)

            self.assertEqual("200 OK", response.status)

    def test_launch_new_window_unauthorized(self):
        self.init_block()

        with patch('webob.Request') as request:
            request.cookies = Mock()
            request.cookies = {'fake': 'cookie'}
            response = self.block.launch_new_window(request)

            self.assertEqual("401 Unauthorized", response.status)
            self.assertEqual(b'Unauthorized', response.body)

    def test_fullscreen_setting(self):
        self.init_block()
        settings = get_xblock_settings()
        enable_fullscreen = self.block.get_enable_fullscreen(settings)

        # by default the setting is to be inherited from global settings
        self.assertEqual("inherit", self.block.enable_fullscreen)
        self.assertEqual(settings.get("enable_fullscreen"), enable_fullscreen)

        # If the XBlock attribute is used to enable/disable the feature
        # the attribute value is used
        self.block.enable_fullscreen = "true"
        enable_fullscreen = self.block.get_enable_fullscreen(settings)
        self.assertEqual(True, enable_fullscreen)

        self.block.enable_fullscreen = "false"
        enable_fullscreen = self.block.get_enable_fullscreen(settings)
        self.assertEqual(False, enable_fullscreen)


class TestStackamoleXBlockErrorPaths(TestCase):
    """
    Tests for error/exception paths in StackamoleXBlock that were not
    previously covered.
    """

    def _make_block_from_file(self, block_id):
        """Helper to parse an XML file and return a StackamoleXBlock."""
        block_type = 'stackamole'
        self.runtime.resources_fs = OSFS('tests/resources/course')
        def_id = self.runtime.id_generator.create_definition(block_type)
        usage_id = self.runtime.id_generator.create_usage(def_id)
        scope_ids = ScopeIds('user', block_type, def_id, usage_id)

        fake_location = Mock()
        fake_location.block_id = block_id
        self.runtime.id_generator = Mock()
        self.runtime.id_generator.create_definition = Mock(
            return_value=fake_location)

        node = etree.Element(block_type)
        node.set('filename', block_id)
        block = StackamoleXBlock.parse_xml(
            node, self.runtime, scope_ids)
        return block, scope_ids

    def setUp(self):
        self.runtime = WorkbenchRuntime()
        self.scope_ids = ScopeIds(
            'user', 'stackamole', 'def_id', 'usage_id')
        # Set up mock resources_fs so parse_xml can find the XML file
        self.runtime.resources_fs = OSFS('tests/resources/course')

    def test_validate_hastexo_block_type_warning(self):
        """
        validate() should produce a warning when block_type is 'hastexo'.
        """
        block = self.runtime.construct_xblock_from_class(
            StackamoleXBlock, self.scope_ids)

        # Simulate a hastexo block type
        block.scope_ids = Mock(block_type='hastexo')

        validation = block.validate()
        messages = [
            msg.text for msg in validation.messages
        ]
        # Should contain the deprecation warning
        self.assertTrue(
            any('hastexo' in msg for msg in messages)
        )

    def test_validate_normal_block_no_warning(self):
        """
        validate() should produce no hastexo-specific warning for
        normal 'stackamole' block types.
        """
        block = self.runtime.construct_xblock_from_class(
            StackamoleXBlock, self.scope_ids)

        validation = block.validate()
        messages = [
            msg.text for msg in validation.messages
        ]
        # Should not contain the hastexo warning
        self.assertFalse(
            any('hastexo' in msg for msg in messages)
        )

    def test_parse_xml_file_not_found(self):
        """
        parse_xml() should raise FileNotFoundError when the referenced
        XML file does not exist.
        """
        block_type = 'stackamole'
        fake_location = Mock()
        fake_location.block_id = 'nonexistent/lab'
        id_generator = Mock()
        id_generator.create_definition = Mock(
            return_value=fake_location)

        node = etree.Element(block_type)
        node.set('filename', 'nonexistent_file')

        mock_runtime = Mock()
        mock_runtime.resources_fs.exists = Mock(return_value=False)
        mock_runtime.id_generator = id_generator

        with self.assertRaises(FileNotFoundError) as ctx:
            StackamoleXBlock.parse_xml(
                node, mock_runtime, self.scope_ids)

        self.assertIn('nonexistent_file.xml', str(ctx.exception))

    def test_parse_xml_unknown_tag(self):
        """
        parse_xml() should log a warning for unknown XML tags in the
        file-based parsing path.
        """
        block_type = 'stackamole'
        block_id = 'fake_lab_unknown_tag'

        # We need to create a temporary test XML file with an unknown tag
        # Use the existing course resources directory
        temp_dir = 'tests/resources/course'
        fake_location = Mock()
        fake_location.block_id = block_id
        id_generator = Mock()
        id_generator.create_definition = Mock(return_value=fake_location)

        # Create the XML file with an unknown tag
        xml_content = textwrap.dedent("""\
        <stackamole
          stack_template_path='hot_lab.yaml'
          stack_user_name='training'>
          <unknown_tag>some content</unknown_tag>
        </stackamole>
        """)
        filepath = os.path.join(temp_dir, 'stackamole',
                                block_id.replace(':', '/') + '.xml')
        os.makedirs(os.path.dirname(filepath), exist_ok=True)
        with open(filepath, 'w') as f:
            f.write(xml_content)

        try:
            node = etree.Element(block_type)
            node.set('filename', block_id)

            self.runtime.resources_fs = OSFS(temp_dir)
            self.runtime.id_generator = id_generator

            scope_ids = ScopeIds(
                'user', block_type, 'def_id', 'usage_id')

            with self.assertLogs(
                    'stackamole.stackamole', level='WARNING'
            ) as cm:
                block = StackamoleXBlock.parse_xml(
                    node, self.runtime, scope_ids)
                self.assertIsInstance(block, StackamoleXBlock)
                self.assertTrue(
                    any('Unknown attribute' in record.message
                        for record in cm.records)
                )
        finally:
            # Clean up the temporary file
            if os.path.exists(filepath):
                os.remove(filepath)
            # Clean up the stackamole dir if empty
            stackamole_dir = os.path.join(temp_dir, 'stackamole')
            if os.path.exists(stackamole_dir):
                try:
                    os.rmdir(stackamole_dir)
                except OSError:
                    pass

    def test_launch_stack_task(self):
        """
        launch_stack_task() should call LaunchStackTask.apply_async with
        the correct time limits.
        """
        from stackamole.tasks import LaunchStackTask

        block, _ = self._make_block_from_file('fake_lab_1')

        block.stack_user_name = 'training'
        block.stack_run = 'test_run'
        block.hook_script = ''
        block.hook_events = {}
        block.stack_protocol = 'ssh'
        block.providers = [{"name": "provider1", "capacity": -1}]
        block.provider = ''

        with patch.object(
                LaunchStackTask, 'apply_async',
                return_value=Mock(id='task_123')) as mock_apply:
            with patch.object(
                    block, 'get_launch_timeout', return_value=300):
                result = block.launch_stack_task({}, {"stack_id": "1"})
                mock_apply.assert_called_once()
                # Verify it was called with the correct kwargs
                call_kwargs = mock_apply.call_args
                self.assertEqual(
                    call_kwargs.kwargs['kwargs']['stack_id'], '1')
                self.assertIsInstance(result, Mock)

    def test_launch_stack_task_result(self):
        """
        launch_stack_task_result() should return an AsyncResult wrapper.
        """
        from stackamole.tasks import LaunchStackTask

        with patch.object(
                LaunchStackTask, 'AsyncResult',
                return_value=Mock(id='result_456')) as mock_async:
            block, _ = self._make_block_from_file('fake_lab_1')

            result = block.launch_stack_task_result('task_123')
            mock_async.assert_called_once_with('task_123')
            self.assertIsInstance(result, Mock)

    def test_set_port(self):
        """
        set_port() should update the stack's port in the database.
        """
        from stackamole.models import Stack
        from django.contrib.auth.models import User
        from webob import Request

        learner, _ = User.objects.get_or_create(
            username='set_port_user',
            email='set_port@example.com'
        )
        Stack.objects.filter(
            student_id='set_port_student',
            course_id='set_port_course',
        ).delete()

        stack, _ = Stack.objects.get_or_create(
            student_id='set_port_student',
            course_id='set_port_course',
            learner=learner,
            name='port_test_stack',
            status='CREATE_COMPLETE',
            port=3389,
        )

        block, _ = self._make_block_from_file('fake_lab_1')
        block.stack_name = 'port_test_stack'
        block.stack_user_name = 'training'

        # Mock get_block_ids since it relies on the runtime which isn't
        # fully set up in tests
        with patch.object(block, 'get_block_ids',
                          return_value=(
                              'set_port_course', 'set_port_student')):
            # set_port is decorated with @XBlock.json_handler, which expects
            # a Request object with a body containing JSON data
            request = Request.blank('/')
            request.method = 'POST'
            request.body = json.dumps({'port': 8080}).encode('utf-8')

            block.set_port(request)

            # Verify the stack's port was updated
            stack.refresh_from_db()
            self.assertEqual(stack.port, 8080)

    def test_check_progress_task(self):
        """
        check_progress_task() should call
        CheckStudentProgressTask.apply_async with the correct parameters.
        """
        from stackamole.tasks import CheckStudentProgressTask

        block, _ = self._make_block_from_file('fake_lab_1')

        block.tests = ['test script']

        with patch.object(
                CheckStudentProgressTask, 'apply_async',
                return_value=Mock(id='check_789')) as mock_apply:
            result = block.check_progress_task(
                300,
                tests=['test'],
                stack_ip='127.0.0.1',
                stack_user_name='training',
                stack_key='key',
            )
            mock_apply.assert_called_once()
            self.assertEqual(result.id, 'check_789')

    def test_check_progress_task_result(self):
        """
        check_progress_task_result() should return an AsyncResult wrapper.
        """
        from stackamole.tasks import CheckStudentProgressTask

        with patch.object(
                CheckStudentProgressTask, 'AsyncResult',
                return_value=Mock(id='check_result')) as mock_async:
            block, _ = self._make_block_from_file('fake_lab_1')

            block.check_progress_task_result('check_789')
            mock_async.assert_called_once_with('check_789')

    def test_has_submitted_answer(self):
        """
        has_submitted_answer() should return True when a score is set.
        """
        block, _ = self._make_block_from_file('fake_lab_1')

        # No score set yet
        self.assertFalse(block.has_submitted_answer())

        # Set a score
        from xblock.scorable import Score
        block.set_score(Score(0.8, 1.0))

        self.assertTrue(block.has_submitted_answer())

    def test_get_score_no_score(self):
        """
        get_score() should return None and log a warning when no score
        has been earned yet.
        """
        block, _ = self._make_block_from_file('fake_lab_1')

        # No score set yet
        with self.assertLogs('stackamole.stackamole', level='WARNING') as cm:
            result = block.get_score()
            self.assertIsNone(result)
            self.assertTrue(
                any('No score' in record.message for record in cm.records)
            )

    def test_get_score_with_score(self):
        """
        get_score() should return a Score when one is set.
        """
        from xblock.scorable import Score

        block, _ = self._make_block_from_file('fake_lab_1')

        block.set_score(Score(0.5, 1.0))
        score = block.get_score()

        self.assertIsInstance(score, Score)
        self.assertEqual(score.raw_earned, 0.5)
        self.assertEqual(score.raw_possible, 1.0)

    def test_calculate_score(self):
        """
        calculate_score() should return the stored score.
        """
        from xblock.scorable import Score

        block, _ = self._make_block_from_file('fake_lab_1')

        # With no score, should return None
        self.assertIsNone(block.calculate_score())

        # With a score, should return the stored Score
        block.set_score(Score(0.75, 1.0))
        score = block.calculate_score()
        self.assertIsInstance(score, Score)
        self.assertEqual(score.raw_earned, 0.75)

    def test_workbench_scenarios(self):
        """
        workbench_scenarios() should return a list with one scenario tuple.
        """
        scenarios = StackamoleXBlock.workbench_scenarios()
        self.assertIsInstance(scenarios, list)
        self.assertEqual(len(scenarios), 1)
        scenario = scenarios[0]
        self.assertEqual(len(scenario), 2)
        self.assertEqual(scenario[0], "StackamoleXBlock")
        self.assertIsInstance(scenario[1], str)
        self.assertIn('<stackamole/>', scenario[1])
