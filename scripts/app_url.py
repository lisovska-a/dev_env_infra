"""Discover the HTTPS entry point without Terraform state access or a fixed CDN ID."""
import os
from ssm_command import aws


def app_url():
    lb = aws('elbv2', 'describe-load-balancers', '--names', os.environ['ALB_NAME'])['LoadBalancers'][0]
    distributions = aws('cloudfront', 'list-distributions')['DistributionList'].get('Items', [])
    matches = [item for item in distributions if item['Enabled'] and any(
        origin['DomainName'] == lb['DNSName'] for origin in item['Origins']['Items'])]
    if len(matches) != 1:
        raise ValueError('Expected one enabled CloudFront distribution for the app ALB; finish the HTTPS infrastructure rollout first')
    if matches[0]['Status'] != 'Deployed':
        raise ValueError('CloudFront is still deploying; wait for the infrastructure workflow to finish')
    return 'https://' + matches[0]['DomainName']


if __name__ == '__main__':
    print(app_url())
