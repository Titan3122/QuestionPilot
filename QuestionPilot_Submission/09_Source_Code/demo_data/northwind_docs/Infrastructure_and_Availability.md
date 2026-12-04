# Northwind Analytics - Infrastructure and Availability

## Hosting
The platform runs on Amazon Web Services in multiple Availability Zones. Application servers run in containers behind a load balancer and a web application firewall (AWS WAF). Production, staging and development are separate AWS accounts.

## Network
Databases are in private subnets and are not reachable from the internet. Administrative access requires the VPN and MFA. Network traffic between services is restricted by security groups.

## Availability
We commit to a monthly uptime of 99.9 percent in our service level agreement. Planned maintenance is announced 5 days in advance.

## Backup and disaster recovery
Databases are backed up automatically every day and continuously with point-in-time recovery. Backups are encrypted and kept for 35 days. Our recovery point objective (RPO) is 1 hour and our recovery time objective (RTO) is 4 hours. The disaster recovery plan is tested once a year by restoring the platform in a second AWS region.

## Capacity
Capacity scales automatically with load. Performance and error rates are monitored 24 hours a day.
