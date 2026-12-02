{
    'name': 'Getnet / Santander Web Checkout',
    'version': '19.0.1.0.8',
    'category': 'Accounting/Payment Providers',
    'summary': 'Getnet Chile Web Checkout payment provider',
    'description': 'Redirect payment provider for Getnet / Santander Web Checkout in Chile.',
    'depends': ['payment', 'website_sale'],
    'data': [
        'views/payment_provider_views.xml',
        'views/payment_getnet_templates.xml',
        'data/payment_provider_data.xml',
        'data/ir_cron_data.xml',
    ],
    'assets': {},
    'license': 'LGPL-3',
    'installable': True,
    'application': False,
}

