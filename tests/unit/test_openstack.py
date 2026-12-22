from unittest import TestCase
from unittest.mock import patch, MagicMock
from stackamole.openstack import OpenStackCloud


class TestOpenStackCloud(TestCase):
    def setUp(self):
        self.credentials = {
            "os_auth_url": "bogus_auth_url",
            "os_username": "bogus_username",
            "os_password": "bogus_password",
            "os_user_id": "bogus_user_id",
            "os_user_domain_id": "bogus_user_domain_id",
            "os_user_domain_name": "bogus_user_domain_name",
            "os_project_id": "bogus_project_id",
            "os_project_name": "bogus_project_name",
            "os_project_domain_id": "bogus_project_domain_id",
            "os_project_domain_name": "bogus_project_domain_name",
            "os_region_name": "bogus_region_name"
        }
        patchers = {
            "connection": patch("stackamole.openstack.connection"),
        }
        self.mocks = {}
        for mock_name, patcher in patchers.items():
            self.mocks[mock_name] = patcher.start()
            self.mocks[mock_name].Connection = MagicMock()
            self.addCleanup(patcher.stop)

    def test_init(self):
        cloud_wrapper = OpenStackCloud(**self.credentials)
        for key in self.credentials:
            self.assertEqual(self.credentials[key],
                             cloud_wrapper._options[key])

    def test_get_connection(self):
        cloud_wrapper = OpenStackCloud(**self.credentials)
        cloud_wrapper.get_connection()
        self.mocks["connection"].Connection.assert_called_once_with(
            auth={
                'username': self.credentials['os_username'],
                'user_id': self.credentials['os_user_id'],
                'user_domain_id':
                    self.credentials['os_user_domain_id'],
                'user_domain_name':
                    self.credentials['os_user_domain_name'],
                'password': self.credentials['os_password'],
                'auth_url': self.credentials['os_auth_url'],
                'project_id': self.credentials['os_project_id'],
                'project_name': self.credentials['os_project_name'],
                'project_domain_id':
                    self.credentials['os_project_domain_id'],
                'project_domain_name':
                    self.credentials['os_project_domain_name'],
            },
            region_name=self.credentials['os_region_name'],
        )

    def test_get_connection_with_tenant_creds(self):
        self.credentials['os_tenant_id'] = self.credentials['os_project_id']
        self.credentials['os_tenant_name'] = \
            self.credentials['os_project_name']
        self.credentials['os_project_id'] = ""
        self.credentials['os_project_name'] = ""
        cloud_wrapper = OpenStackCloud(**self.credentials)
        cloud_wrapper.get_connection()
        self.mocks["connection"].Connection.assert_called_once_with(
            auth={
                'username': self.credentials['os_username'],
                'user_id': self.credentials['os_user_id'],
                'user_domain_id':
                    self.credentials['os_user_domain_id'],
                'user_domain_name':
                    self.credentials['os_user_domain_name'],
                'password': self.credentials['os_password'],
                'auth_url': self.credentials['os_auth_url'],
                'project_id': self.credentials['os_tenant_id'],
                'project_name': self.credentials['os_tenant_name'],
                'project_domain_id':
                    self.credentials['os_project_domain_id'],
                'project_domain_name':
                    self.credentials['os_project_domain_name'],
            },
            region_name=self.credentials['os_region_name'],
        )

    def test_get_connection_without_region(self):
        self.credentials["os_region_name"] = ""
        cloud_wrapper = OpenStackCloud(**self.credentials)
        cloud_wrapper.get_connection()
        self.mocks["connection"].Connection.assert_called_once_with(
            auth={
                'username': self.credentials['os_username'],
                'user_id': self.credentials['os_user_id'],
                'user_domain_id':
                    self.credentials['os_user_domain_id'],
                'user_domain_name':
                    self.credentials['os_user_domain_name'],
                'password': self.credentials['os_password'],
                'auth_url': self.credentials['os_auth_url'],
                'project_id': self.credentials['os_project_id'],
                'project_name': self.credentials['os_project_name'],
                'project_domain_id':
                    self.credentials['os_project_domain_id'],
                'project_domain_name':
                    self.credentials['os_project_domain_name'],
            },
            region_name="",
        )
