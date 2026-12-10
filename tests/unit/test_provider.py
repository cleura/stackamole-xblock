import ddt

from unittest import TestCase
from unittest.mock import Mock, patch, call
try:
    from openstack.exceptions import OpenStackException
except ImportError:
    # openstacksdk >= 4.19 renamed OpenStackException to SDKException
    from openstack.exceptions import SDKException as OpenStackException

try:
    from openstack.exceptions import ResourceNotFound
except ImportError:
    # openstacksdk < 4.19 didn't have ResourceNotFound, use HTTPException
    from openstack.exceptions import HTTPException as ResourceNotFound

from stackamole.provider import (Provider, OpenstackProvider,
                                 ProviderException)


OPENSTACK_EXCEPTIONS = [
    OpenStackException,
]


@ddt.ddt
class TestOpenstackProvider(TestCase):
    def get_cloud_mock(self):
        return (self.mocks["OpenStackCloud"]
                .return_value.get_connection.return_value)

    def setUp(self):
        self.stack_name = "bogus_stack_name"
        self.stack_user_name = "bogus_stack_user_name"
        self.stack_ip = "127.0.0.1"
        self.stack_key = u"bogus_stack_key"
        self.stack_password = "bogus_stack_password"
        self.stack_template = "bogus_stack_template"
        self.stack_environment = "bogus_environment"
        self.protocol = "ssh"
        self.port = None
        self.stack_run = "bogus_run"
        self.course_id = "bogus_course_id"
        self.student_id = "bogus_student_id"
        self.provider_name = "bogus_provider"

        # Create a set of mock stacks to be returned by the cloud mock.
        self.stacks = {}
        self.stack_states = (
            "CREATE_IN_PROGRESS",
            "CREATE_FAILED",
            "CREATE_COMPLETE",
            "SUSPEND_IN_PROGRESS",
            "SUSPEND_FAILED",
            "SUSPEND_COMPLETE",
            "RESUME_IN_PROGRESS",
            "RESUME_FAILED",
            "RESUME_COMPLETE",
            "DELETE_IN_PROGRESS",
            "DELETE_FAILED",
            "DELETE_COMPLETE"
        )

        for state in self.stack_states:
            stack = Mock()
            stack.stack_name = "%s_stack" % state.lower()
            stack.stack_status = state
            stack.id = "%s_ID" % state
            stack.outputs = [
                {"output_key": "public_ip",
                 "output_value": self.stack_ip},
                {"output_key": "private_key",
                 "output_value": self.stack_key},
                {"output_key": "password",
                 "output_value": self.stack_password},
                {"output_key": "reboot_on_resume",
                 "output_value": None},
            ]
            self.stacks[state] = stack

        self.mock_provider_config = {
            "type": "openstack",
            "os_auth_url": "bogus_auth_url",
            "os_auth_token": "",
            "os_username": "bogus_username",
            "os_password": "bogus_password",
            "os_user_id": "",
            "os_user_domain_id": "",
            "os_user_domain_name": "",
            "os_project_id": "bogus_project_id",
            "os_project_name": "",
            "os_project_domain_id": "",
            "os_project_domain_name": "",
            "os_region_name": "bogus_region_name"
        }

        # Mock settings
        self.settings = {
            "sleep_timeout": 0,
            "providers": {
                self.provider_name: self.mock_provider_config
            }
        }

        # Patchers
        patchers = {
            "OpenStackCloud": patch("stackamole.provider.OpenStackCloud"),
            "settings": patch.dict("stackamole.common.DEFAULT_SETTINGS",
                                   self.settings),
        }
        self.mocks = {}
        for mock_name, patcher in patchers.items():
            self.mocks[mock_name] = patcher.start()
            self.addCleanup(patcher.stop)

    def test_init(self):
        # Run
        provider = Provider.init(self.provider_name)

        # Assert
        self.assertIsInstance(provider, OpenstackProvider)
        self.assertNotEqual(provider.cloud, None)

    def test_init_missing_configuration(self):
        self.settings["providers"].pop(self.provider_name)

        with self.assertRaises(ProviderException):
            Provider.init(self.provider_name)

    def test_generate_ssh_keys(self):
        provider = Provider.init(self.provider_name)

        # ed25519 key
        keypair = provider.generate_key_pair(key_type='ed25519')
        self.assertNotEqual(keypair['private_key'], None)
        self.assertIn('ssh-ed25519', keypair['public_key'])

        # rsa key
        keypair = provider.generate_key_pair(key_type='rsa')
        self.assertNotEqual(keypair['private_key'], None)
        self.assertIn('ssh-rsa', keypair['public_key'])

        # by default will generate rsa key
        keypair = provider.generate_key_pair()
        self.assertNotEqual(keypair['private_key'], None)
        self.assertIn('ssh-rsa', keypair['public_key'])

    def test_no_provider_type_defaults_to_openstack(self):
        # Setup
        self.settings["providers"][self.provider_name].pop("type")

        # Run
        provider = Provider.init(self.provider_name)

        # Assert
        self.assertIsInstance(provider, OpenstackProvider)
        self.assertNotEqual(provider.cloud, None)

    def test_not_supported_provider_type(self):
        self.settings["providers"][self.provider_name]["type"] = "gcloud"

        with self.assertRaises(ProviderException):
            Provider.init(self.provider_name)

    def test_list_existing_stacks(self):
        # Setup
        cloud = self.get_cloud_mock()
        mock_stacks = [
            self.stacks["CREATE_COMPLETE"],
            self.stacks["RESUME_COMPLETE"]
        ]
        cloud.orchestration.list_stacks.return_value = mock_stacks

        # Run
        provider = Provider.init(self.provider_name)
        stacks = provider.get_stacks()

        # Assert
        self.assertIsInstance(stacks, list)
        self.assertEqual(len(stacks), 2)
        self.assertEqual(mock_stacks[0].stack_name, stacks[0]["name"])
        self.assertEqual(mock_stacks[1].stack_name, stacks[1]["name"])
        self.assertEqual(mock_stacks[0].stack_status, stacks[0]["status"])
        self.assertEqual(mock_stacks[1].stack_status, stacks[1]["status"])

    def test_list_existing_stacks_empty(self):
        # Setup
        cloud = self.get_cloud_mock()
        cloud.orchestration.list_stacks.return_value = []

        # Run
        provider = Provider.init(self.provider_name)
        stacks = provider.get_stacks()

        # Assert
        self.assertIsInstance(stacks, list)
        self.assertEqual(len(stacks), 0)

    def test_list_existing_stacks_not_found(self):
        # Setup
        cloud = self.get_cloud_mock()
        cloud.orchestration.list_stacks.side_effect = ResourceNotFound

        # Run
        provider = Provider.init(self.provider_name)
        stacks = provider.get_stacks()

        # Assert
        self.assertIsInstance(stacks, list)
        self.assertEqual(len(stacks), 0)

    @ddt.data(*OPENSTACK_EXCEPTIONS)
    def test_list_existing_stacks_exception(self, exception):
        # Setup
        cloud = self.get_cloud_mock()
        cloud.orchestration.list_stacks.side_effect = exception

        # Run
        provider = Provider.init(self.provider_name)
        with self.assertRaises(ProviderException):
            provider.get_stacks()

    def test_get_unexistent_stack(self):
        # Setup
        status = "DELETE_COMPLETE"
        mock_stack = self.stacks[status]
        cloud = self.get_cloud_mock()
        cloud.orchestration.get_stack.side_effect = [
            ResourceNotFound
        ]

        # Run
        provider = Provider.init(self.provider_name)
        stack = provider.get_stack(mock_stack.id)

        # Assert
        self.assertIsInstance(stack, dict)
        self.assertEqual(status, stack["status"])
        self.assertIsInstance(stack["outputs"], dict)
        self.assertFalse(stack["outputs"])

    def test_get_existing_stack(self):
        # Setup
        status = "CREATE_COMPLETE"
        mock_stack = self.stacks[status]
        cloud = self.get_cloud_mock()
        cloud.orchestration.get_stack.side_effect = [mock_stack]

        # Run
        provider = Provider.init(self.provider_name)
        stack = provider.get_stack(mock_stack.id)

        # Assert
        self.assertIsInstance(stack, dict)
        self.assertEqual(status, stack["status"])
        self.assertIsInstance(stack["outputs"], dict)
        expected_outputs = {
            "public_ip": self.stack_ip,
            "private_key": self.stack_key,
            "password": self.stack_password,
            "reboot_on_resume": None,
        }
        self.assertEqual(stack["outputs"], expected_outputs)

    @ddt.data(*OPENSTACK_EXCEPTIONS)
    def test_heat_exception_on_get(self, exception):
        # Setup
        cloud = self.get_cloud_mock()
        cloud.orchestration.get_stack.side_effect = [
            exception
        ]
        status = "CREATE_COMPLETE"
        mock_stack = self.stacks[status]

        # Run
        with self.assertRaises(ProviderException):
            provider = Provider.init(self.provider_name)
            provider.get_stack(mock_stack.id)

    def test_create_stack_with_no_template_fails(self):
        with self.assertRaises(ProviderException):
            provider = Provider.init(self.provider_name)
            provider.create_stack(
                self.stack_name, self.stack_run, key_type="")

    @ddt.data('rsa', 'ed25519')
    def test_create_stack_generate_keys(self, key_type):
        cloud = self.get_cloud_mock()

        mock_stack = Mock()
        mock_stack.id = self.stack_name
        mock_stack.stack_status = "CREATE_COMPLETE"
        mock_stack.outputs = [
            {"output_key": "public_ip",
             "output_value": self.stack_ip},
            {"output_key": "private_key",
             "output_value": self.stack_key},
            {"output_key": "password",
             "output_value": self.stack_password},
            {"output_key": "reboot_on_resume",
             "output_value": None},
        ]
        cloud.orchestration.create_stack.return_value = mock_stack
        cloud.orchestration.get_stack.return_value = mock_stack

        provider = Provider.init(self.provider_name)
        keypair = provider.generate_key_pair(key_type=key_type)

        with patch('stackamole.provider.Provider.generate_key_pair') \
                as generate_mock:

            generate_mock.return_value = keypair

            provider.set_template(self.stack_template)
            provider.set_environment(self.stack_environment)
            stack = provider.create_stack(
                self.stack_name, self.stack_run, key_type=key_type)

            # Assertions
            self.assertIsInstance(stack, dict)
            self.assertEqual(keypair['private_key'], stack['private_key'])
            self.assertEqual("CREATE_COMPLETE", stack["status"])

            cloud.compute.create_keypair.assert_called_with(
                name=self.stack_name,
                public_key=keypair["public_key"],
                key_type='ssh'
            )
            cloud.orchestration.create_stack.assert_called_with(
                stack_name=self.stack_name,
                template=self.stack_template,
                environment=self.stack_environment,
                parameters={"run": self.stack_run}
            )

    def test_create_stack_generate_keys_exception(self):
        cloud = self.get_cloud_mock()

        cloud.compute.create_keypair.side_effect = [
            OpenStackException("")
        ]

        with self.assertRaises(ProviderException):
            provider = Provider.init(self.provider_name)
            provider.set_template(self.stack_template)
            provider.set_environment(self.stack_environment)
            provider.create_stack(self.stack_name,
                                  self.stack_run,
                                  key_type='ed25519')

    def test_create_stack_success(self):
        # Setup
        cloud = self.get_cloud_mock()
        cloud.orchestration.create_stack.return_value = Mock(
            id=self.stack_name)
        cloud.orchestration.get_stack.side_effect = [
            self.stacks["CREATE_IN_PROGRESS"],
            self.stacks["CREATE_IN_PROGRESS"],
            self.stacks["CREATE_COMPLETE"]
        ]

        # Run
        provider = Provider.init(self.provider_name)
        provider.set_template(self.stack_template)
        provider.set_environment(self.stack_environment)
        stack = provider.create_stack(
            self.stack_name, self.stack_run, key_type="")

        # Assertions
        self.assertIsInstance(stack, dict)
        self.assertEqual("CREATE_COMPLETE", stack["status"])
        self.assertIsInstance(stack["outputs"], dict)
        expected_outputs = {
            "public_ip": self.stack_ip,
            "private_key": self.stack_key,
            "password": self.stack_password,
            "reboot_on_resume": None,
        }
        self.assertEqual(stack["outputs"], expected_outputs)
        cloud.orchestration.create_stack.assert_called_with(
            stack_name=self.stack_name,
            template=self.stack_template,
            environment=self.stack_environment,
            parameters={"run": self.stack_run}
        )

    @ddt.data(*OPENSTACK_EXCEPTIONS)
    def test_create_stack_exception_on_create(self, exception):
        # Setup
        cloud = self.get_cloud_mock()
        cloud.orchestration.create_stack.side_effect = [
            exception
        ]

        # Run
        with self.assertRaises(ProviderException):
            provider = Provider.init(self.provider_name)
            provider.set_template(self.stack_template)
            provider.create_stack(
                self.stack_name, self.stack_run, key_type="")

    @ddt.data(*OPENSTACK_EXCEPTIONS)
    def test_create_stack_exception_on_get(self, exception):
        # Setup
        cloud = self.get_cloud_mock()
        mock_stack = Mock(id=self.stack_name)
        cloud.orchestration.create_stack.return_value = mock_stack
        cloud.orchestration.get_stack.side_effect = [
            self.stacks["CREATE_IN_PROGRESS"],
            exception
        ]

        # Run
        with self.assertRaises(ProviderException):
            provider = Provider.init(self.provider_name)
            provider.set_template(self.stack_template)
            provider.create_stack(
                self.stack_name, self.stack_run, key_type="")

    def test_create_stack_http_500_on_get(self):
        """
        create_stack() should raise ProviderException when
        cloud.orchestration.get_stack() returns an HTTP 500 error
        during the polling loop.
        """
        # Setup
        cloud = self.get_cloud_mock()
        mock_stack = Mock(id=self.stack_name)
        cloud.orchestration.create_stack.return_value = mock_stack
        # First get() returns IN_PROGRESS, second get() in polling loop
        # raises OpenStackException
        cloud.orchestration.get_stack.side_effect = [
            self.stacks["CREATE_IN_PROGRESS"],
            OpenStackException("HTTP 500")
        ]

        # Run
        with self.assertRaises(ProviderException):
            provider = Provider.init(self.provider_name)
            provider.set_template(self.stack_template)
            provider.create_stack(
                self.stack_name, self.stack_run, key_type="")

    def test_create_stack_http_500_on_first_get(self):
        """
        create_stack() should raise ProviderException when
        cloud.orchestration.get_stack() returns an HTTP 500 error
        on the first call after stack creation.
        """
        # Setup
        cloud = self.get_cloud_mock()
        mock_stack = Mock(id=self.stack_name)
        cloud.orchestration.create_stack.return_value = mock_stack
        # First (and only) get() call raises OpenStackException
        cloud.orchestration.get_stack.side_effect = [
            OpenStackException("HTTP 500")
        ]

        # Run
        with self.assertRaises(ProviderException):
            provider = Provider.init(self.provider_name)
            provider.set_template(self.stack_template)
            provider.create_stack(
                self.stack_name, self.stack_run, key_type="")

    def test_create_stack_not_found_on_get(self):
        # Setup
        cloud = self.get_cloud_mock()
        mock_stack = Mock(id=self.stack_name)
        cloud.orchestration.create_stack.return_value = mock_stack
        cloud.orchestration.get_stack.side_effect = [
            self.stacks["CREATE_IN_PROGRESS"],
            ResourceNotFound
        ]

        # Run
        with self.assertRaises(ProviderException):
            provider = Provider.init(self.provider_name)
            provider.set_template(self.stack_template)
            provider.create_stack(
                self.stack_name, self.stack_run, key_type="")

    def test_create_stack_failure(self):
        # Setup
        cloud = self.get_cloud_mock()
        mock_stack = Mock(id=self.stack_name)
        cloud.orchestration.create_stack.return_value = mock_stack
        cloud.orchestration.get_stack.side_effect = [
            self.stacks["CREATE_FAILED"]
        ]

        # Run
        with self.assertRaises(ProviderException):
            provider = Provider.init(self.provider_name)
            provider.set_template(self.stack_template)
            provider.create_stack(
                self.stack_name, self.stack_run, key_type="")

    def test_resume_stack_with_no_reboots(self):
        # Setup
        cloud = self.get_cloud_mock()
        cloud.orchestration.get_stack.side_effect = [
            self.stacks["RESUME_IN_PROGRESS"],
            self.stacks["RESUME_IN_PROGRESS"],
            self.stacks["RESUME_COMPLETE"]
        ]

        # Run
        provider = Provider.init(self.provider_name)
        stack = provider.resume_stack(self.stack_name)

        # Assertions
        self.assertIsInstance(stack, dict)
        self.assertEqual("RESUME_COMPLETE", stack["status"])
        self.assertIsInstance(stack["outputs"], dict)
        expected_outputs = {
            "public_ip": self.stack_ip,
            "private_key": self.stack_key,
            "password": self.stack_password,
            "reboot_on_resume": None,
        }
        self.assertEqual(stack["outputs"], expected_outputs)
        cloud.orchestration.resume_stack.assert_called_with(
            stack_id=self.stack_name
        )

    def test_resume_stack_with_reboots(self):
        # Setup
        mock_stack = self.stacks["RESUME_COMPLETE"]
        servers = ["server1", "server2"]
        mock_stack.outputs = [
            {"output_key": "public_ip",
             "output_value": self.stack_ip},
            {"output_key": "private_key",
             "output_value": self.stack_key},
            {"output_key": "password",
             "output_value": self.stack_password},
            {"output_key": "reboot_on_resume",
             "output_value": servers}
        ]
        cloud = self.get_cloud_mock()
        cloud.orchestration.get_stack.side_effect = [
            self.stacks["RESUME_COMPLETE"]
        ]

        # Run
        provider = Provider.init(self.provider_name)
        stack = provider.resume_stack(self.stack_name)

        # Assertions
        self.assertIsInstance(stack, dict)
        self.assertEqual("RESUME_COMPLETE", stack["status"])
        self.assertIsInstance(stack["outputs"], dict)
        expected_outputs = {
            "public_ip": self.stack_ip,
            "private_key": self.stack_key,
            "password": self.stack_password,
            "reboot_on_resume": servers,
        }
        self.assertEqual(stack["outputs"], expected_outputs)
        cloud.orchestration.resume_stack.assert_called_with(
            stack_id=self.stack_name
        )
        cloud.compute.reboot_server.assert_has_calls([
            call(servers[0], reboot_type='HARD'),
            call(servers[1], reboot_type='HARD')
        ])

    @ddt.data(*OPENSTACK_EXCEPTIONS)
    def test_resume_stack_with_nova_exceptions(self, exception):
        # Setup
        mock_stack = self.stacks["RESUME_COMPLETE"]
        servers = ["server1", "server2"]
        mock_stack.outputs = [
            {"output_key": "public_ip",
             "output_value": self.stack_ip},
            {"output_key": "private_key",
             "output_value": self.stack_key},
            {"output_key": "password",
             "output_value": self.stack_password},
            {"output_key": "reboot_on_resume",
             "output_value": servers}
        ]
        cloud = self.get_cloud_mock()
        cloud.orchestration.get_stack.side_effect = [
            self.stacks["RESUME_COMPLETE"]
        ]
        cloud.compute.reboot_server.side_effect = [exception("")]

        # Run
        with self.assertRaises(ProviderException):
            provider = Provider.init(self.provider_name)
            provider.resume_stack(self.stack_name)

    @ddt.data(*OPENSTACK_EXCEPTIONS)
    def test_resume_stack_exception_on_resume(self, exception):
        # Setup
        cloud = self.get_cloud_mock()
        cloud.orchestration.resume_stack.side_effect = [
            exception
        ]

        # Run
        with self.assertRaises(ProviderException):
            provider = Provider.init(self.provider_name)
            provider.resume_stack(self.stack_name)

    @ddt.data(*OPENSTACK_EXCEPTIONS)
    def test_resume_stack_exception_on_get(self, exception):
        # Setup
        cloud = self.get_cloud_mock()
        cloud.orchestration.get_stack.side_effect = [
            self.stacks["RESUME_IN_PROGRESS"],
            exception
        ]

        # Run
        with self.assertRaises(ProviderException):
            provider = Provider.init(self.provider_name)
            provider.resume_stack(self.stack_name)

    def test_resume_stack_not_found_on_get(self):
        # Setup
        cloud = self.get_cloud_mock()
        cloud.orchestration.get_stack.side_effect = [
            self.stacks["RESUME_IN_PROGRESS"],
            ResourceNotFound
        ]

        # Run
        with self.assertRaises(ProviderException):
            provider = Provider.init(self.provider_name)
            provider.resume_stack(self.stack_name)

    def test_resume_stack_failure(self):
        # Setup
        cloud = self.get_cloud_mock()
        cloud.orchestration.get_stack.side_effect = [
            self.stacks["RESUME_FAILED"]
        ]

        # Run
        with self.assertRaises(ProviderException):
            provider = Provider.init(self.provider_name)
            provider.resume_stack(self.stack_name)

    def test_suspend_stack_wait(self):
        # Setup
        cloud = self.get_cloud_mock()
        cloud.orchestration.get_stack.side_effect = [
            self.stacks["SUSPEND_IN_PROGRESS"],
            self.stacks["SUSPEND_IN_PROGRESS"],
            self.stacks["SUSPEND_COMPLETE"],
        ]

        # Run
        provider = Provider.init(self.provider_name)
        provider_stack = provider.suspend_stack(self.stack_name)

        # Assert
        self.assertIsInstance(provider_stack, dict)
        self.assertEqual("SUSPEND_COMPLETE", provider_stack["status"])
        self.assertRaises(KeyError, lambda: provider_stack["outputs"])
        cloud.orchestration.suspend_stack.assert_called_with(
            stack_id=self.stack_name
        )

    def test_suspend_stack_disappeared(self):
        # Setup
        cloud = self.get_cloud_mock()
        cloud.orchestration.get_stack.side_effect = [
            self.stacks["SUSPEND_IN_PROGRESS"],
            ResourceNotFound,
        ]

        # Run
        provider = Provider.init(self.provider_name)
        provider_stack = provider.suspend_stack(self.stack_name)

        # Assert
        self.assertIsInstance(provider_stack, dict)
        self.assertEqual("DELETE_COMPLETE", provider_stack["status"])
        self.assertRaises(KeyError, lambda: provider_stack["outputs"])
        cloud.orchestration.suspend_stack.assert_called_with(
            stack_id=self.stack_name
        )

    def test_suspend_stack_no_wait(self):
        # Setup
        cloud = self.get_cloud_mock()

        # Run
        provider = Provider.init(self.provider_name)
        provider_stack = provider.suspend_stack(self.stack_name, False)

        # Assert
        self.assertIsInstance(provider_stack, dict)
        self.assertEqual("SUSPEND_IN_PROGRESS", provider_stack["status"])
        self.assertRaises(KeyError, lambda: provider_stack["outputs"])
        cloud.orchestration.suspend_stack.assert_called_with(
            stack_id=self.stack_name
        )

    @ddt.data(*OPENSTACK_EXCEPTIONS)
    def test_suspend_stack_heat_failure(self, exception):
        # Setup
        cloud = self.get_cloud_mock()
        cloud.orchestration.suspend_stack.side_effect = [
            exception
        ]

        # Run
        with self.assertRaises(ProviderException):
            provider = Provider.init(self.provider_name)
            provider.suspend_stack(self.stack_name)

    @ddt.data(*OPENSTACK_EXCEPTIONS)
    def test_suspend_stack_exception_on_get(self, exception):
        # Setup
        cloud = self.get_cloud_mock()
        cloud.orchestration.get_stack.side_effect = [
            self.stacks["SUSPEND_IN_PROGRESS"],
            exception
        ]

        # Run
        with self.assertRaises(ProviderException):
            provider = Provider.init(self.provider_name)
            provider.suspend_stack(self.stack_name)

    def test_suspend_stack_failure(self):
        # Setup
        cloud = self.get_cloud_mock()
        cloud.orchestration.get_stack.side_effect = [
            self.stacks["SUSPEND_FAILED"]
        ]

        # Run
        with self.assertRaises(ProviderException):
            provider = Provider.init(self.provider_name)
            provider.suspend_stack(self.stack_name)

    def test_delete_stack_wait(self):
        # Setup
        cloud = self.get_cloud_mock()
        cloud.orchestration.get_stack.side_effect = [
            self.stacks["DELETE_IN_PROGRESS"],
            self.stacks["DELETE_IN_PROGRESS"],
            ResourceNotFound
        ]

        # Run
        provider = Provider.init(self.provider_name)
        provider_stack = provider.delete_stack(self.stack_name)

        # Assert
        self.assertIsInstance(provider_stack, dict)
        self.assertEqual("DELETE_COMPLETE", provider_stack["status"])
        self.assertRaises(KeyError, lambda: provider_stack["outputs"])
        cloud.orchestration.delete_stack.assert_called_with(
            stack_id=self.stack_name
        )

    def test_delete_stack_no_wait(self):
        # Setup
        cloud = self.get_cloud_mock()

        # Run
        provider = Provider.init(self.provider_name)
        provider_stack = provider.delete_stack(self.stack_name, False)

        # Assert
        self.assertIsInstance(provider_stack, dict)
        self.assertEqual("DELETE_IN_PROGRESS", provider_stack["status"])
        self.assertRaises(KeyError, lambda: provider_stack["outputs"])
        cloud.orchestration.delete_stack.assert_called_with(
            stack_id=self.stack_name
        )

    @ddt.data(*OPENSTACK_EXCEPTIONS)
    def test_delete_stack_exception_on_delete(self, exception):
        # Setup
        cloud = self.get_cloud_mock()
        cloud.orchestration.delete_stack.side_effect = [
            exception
        ]

        # Run
        with self.assertRaises(ProviderException):
            provider = Provider.init(self.provider_name)
            provider.delete_stack(self.stack_name)

    @ddt.data(*OPENSTACK_EXCEPTIONS)
    def test_delete_stack_exception_on_get(self, exception):
        # Setup
        cloud = self.get_cloud_mock()
        cloud.orchestration.get_stack.side_effect = [
            self.stacks["DELETE_IN_PROGRESS"],
            exception
        ]

        # Run
        with self.assertRaises(ProviderException):
            provider = Provider.init(self.provider_name)
            provider.delete_stack(self.stack_name)

    def test_delete_stack_failure(self):
        # Setup
        cloud = self.get_cloud_mock()
        cloud.orchestration.get_stack.side_effect = [
            self.stacks["DELETE_FAILED"]
        ]

        # Run
        with self.assertRaises(ProviderException):
            provider = Provider.init(self.provider_name)
            provider.delete_stack(self.stack_name)

    @ddt.data(True, False)
    def test_delete_stack_not_found(self, wait):
        # Setup
        cloud = self.get_cloud_mock()

        cloud.orchestration.delete_stack.side_effect = [
            OpenStackException("HTTP Exception")
        ]

        # Run
        with self.assertRaises(ProviderException):
            provider = Provider.init(self.provider_name)
            provider.delete_stack(self.stack_name, wait)

        cloud.compute.delete_keypair.assert_called_with(
            name=self.stack_name
        )

    @ddt.data(*OPENSTACK_EXCEPTIONS)
    def test_delete_stack_exception_on_keypair_delete(self, exception):
        # Setup
        cloud = self.get_cloud_mock()
        cloud.compute.delete_keypair.side_effect = [
            exception
        ]

        # Run
        with self.assertRaises(ProviderException):
            provider = Provider.init(self.provider_name)
            provider.delete_stack(self.stack_name)

    def test_delete_stack_key_not_found(self):
        # Setup
        cloud = self.get_cloud_mock()
        cloud.compute.delete_keypair.side_effect = [
            ResourceNotFound
        ]
        cloud.orchestration.get_stack.side_effect = [
            self.stacks["DELETE_IN_PROGRESS"],
            self.stacks["DELETE_IN_PROGRESS"],
            ResourceNotFound
        ]

        # Run
        provider = Provider.init(self.provider_name)
        provider_stack = provider.delete_stack(self.stack_name)

        # Assert
        self.assertIsInstance(provider_stack, dict)
        self.assertEqual("DELETE_COMPLETE", provider_stack["status"])
        self.assertRaises(KeyError, lambda: provider_stack["outputs"])
        cloud.orchestration.delete_stack.assert_called_with(
            stack_id=self.stack_name
        )
        cloud.compute.delete_keypair.assert_called_with(
            name=self.stack_name
        )


class TestProviderBaseClass(TestCase):
    """
    Tests for error/exception paths in the base Provider class that were
    not previously covered.
    """

    def setUp(self):
        self.settings = {
            "sleep_timeout": 0,
            "providers": {
                "test_provider": {
                    "type": "openstack",
                    "os_auth_url": "http://example.com",
                    "os_username": "test",
                    "os_password": "test",
                }
            }
        }
        self.patcher = patch.dict("stackamole.common.DEFAULT_SETTINGS",
                                  self.settings)
        self.patcher.start()
        self.addCleanup(self.patcher.stop)

    def test_set_logger(self):
        """
        set_logger() should allow replacing the default logger.
        """
        custom_logger = Mock()
        provider = Provider.init("test_provider")
        provider.set_logger(custom_logger)
        self.assertIs(provider.logger, custom_logger)

    def test_set_capacity_none(self):
        """
        set_capacity() should set capacity to -1 when given None.
        """
        provider = Provider.init("test_provider")
        provider.set_capacity(None)
        self.assertEqual(provider.capacity, -1)

    def test_set_capacity_string_none(self):
        """
        set_capacity() should set capacity to -1 when given 'None' string.
        """
        provider = Provider.init("test_provider")
        provider.set_capacity("None")
        self.assertEqual(provider.capacity, -1)

    def test_set_capacity_invalid(self):
        """
        set_capacity() should set capacity to 0 when given an invalid value.
        """
        provider = Provider.init("test_provider")
        provider.set_capacity("invalid")
        self.assertEqual(provider.capacity, 0)

    def test_set_capacity_valid(self):
        """
        set_capacity() should accept a valid integer string.
        """
        provider = Provider.init("test_provider")
        provider.set_capacity("42")
        self.assertEqual(provider.capacity, 42)

    def test_set_capacity_type_error(self):
        """
        set_capacity() should handle TypeError from int() conversion.
        """
        provider = Provider.init("test_provider")
        provider.set_capacity(object())
        self.assertEqual(provider.capacity, 0)

    def test_set_template_no_template(self):
        """
        set_template() should raise ProviderException when no template
        is provided.
        """
        provider = Provider.init("test_provider")
        with self.assertRaises(ProviderException):
            provider.set_template(None)

        with self.assertRaises(ProviderException):
            provider.set_template("")

    def test_set_environment_no_environment(self):
        """
        set_environment() should raise ProviderException when no
        environment is provided.
        """
        provider = Provider.init("test_provider")
        with self.assertRaises(ProviderException):
            provider.set_environment(None)

        with self.assertRaises(ProviderException):
            provider.set_environment("")

    def test_generate_key_pair_base64_encoded(self):
        """
        generate_key_pair() with encodeb64=True should return a base64-encoded
        private key as bytes.
        """
        import base64
        provider = Provider.init("test_provider")
        keypair = provider.generate_key_pair(encodeb64=True, key_type='rsa')
        # The private key should be base64-encoded bytes
        self.assertIsInstance(keypair['private_key'], bytes)
        # It should be decodable as base64
        decoded = base64.b64decode(keypair['private_key'])
        self.assertIn(b'RSA', decoded)

    def test_generate_random_password(self):
        """
        generate_random_password() should return a lowercase alpha string
        of the given length.
        """
        import string
        provider = Provider.init("test_provider")
        password = provider.generate_random_password(10)
        self.assertEqual(len(password), 10)
        self.assertTrue(password.isspace() is False)
        self.assertTrue(password.islower())
        self.assertTrue(all(c in string.ascii_lowercase for c in password))

    def test_set_template_valid(self):
        """
        set_template() should accept a valid template string.
        """
        provider = Provider.init("test_provider")
        provider.set_template("valid_template_content")
        self.assertEqual(provider.template, "valid_template_content")

    def test_set_environment_valid(self):
        """
        set_environment() should accept a valid environment string.
        """
        provider = Provider.init("test_provider")
        provider.set_environment("valid_env_content")
        self.assertEqual(provider.environment, "valid_env_content")

    def test_init_empty_config(self):
        """
        Provider.__init__() should raise ProviderException when given an
        empty config dictionary.
        """
        with self.assertRaises(ProviderException):
            _ = Provider("test_provider", {}, 0)
