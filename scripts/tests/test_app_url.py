"""Release checks must use the unique HTTPS distribution for their own ALB."""
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import app_url


class AppUrlTest(unittest.TestCase):
    def test_selects_the_enabled_distribution_for_the_application_origin(self):
        def distribution(domain, origin, enabled=True):
            return {'DomainName': domain, 'Enabled': enabled, 'Status': 'Deployed',
                    'Origins': {'Items': [{'DomainName': origin}]}}
        with patch.dict(os.environ, {'ALB_NAME': 'app-alb-dev'}), patch.object(app_url, 'aws', side_effect=[
            {'LoadBalancers': [{'DNSName': 'our-alb.amazonaws.com'}]},
            {'DistributionList': {'Items': [distribution('other.cloudfront.net', 'other-alb.amazonaws.com'),
                                           distribution('old.cloudfront.net', 'our-alb.amazonaws.com', False),
                                           distribution('app.cloudfront.net', 'our-alb.amazonaws.com')]}}
        ]):
            self.assertEqual(app_url.app_url(), 'https://app.cloudfront.net')

    def test_does_not_fall_back_to_the_http_origin(self):
        for items in ([], [{'DomainName': 'app.cloudfront.net', 'Enabled': True, 'Status': 'InProgress',
                           'Origins': {'Items': [{'DomainName': 'our-alb.amazonaws.com'}]}}]):
            with self.subTest(items=items), patch.dict(os.environ, {'ALB_NAME': 'app-alb-dev'}), \
                    patch.object(app_url, 'aws', side_effect=[
                        {'LoadBalancers': [{'DNSName': 'our-alb.amazonaws.com'}]},
                        {'DistributionList': {'Items': items}}
                    ]), self.assertRaises(ValueError):
                app_url.app_url()
