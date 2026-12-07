{
    'name': 'Getnet / Santander Web Checkout',
    'version': '19.0.1.0.14',
    'author': 'Yazbek',
    'category': 'Accounting/Payment Providers',
    'summary': 'Getnet Chile Web Checkout payment provider',
    'description': 'Redirect payment provider for Getnet / Santander Web Checkout in Chile.',
    'depends': ['payment', 'website_sale', 'account_payment'],
    'data': [
        'views/payment_provider_views.xml',
        'views/payment_transaction_views.xml',
        'views/payment_getnet_templates.xml',
        'views/payment_form_templates.xml',
        'data/payment_provider_data.xml',
        'data/ir_cron_data.xml',
    ],
    'assets': {},
    'license': 'LGPL-3',
    'installable': True,
    'application': False,
}

