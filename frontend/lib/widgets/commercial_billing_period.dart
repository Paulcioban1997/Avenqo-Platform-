import 'package:flutter/material.dart';
import 'package:avenqo/i18n/commercial_billing_copy.generated.dart';

class CommercialBillingPeriod extends StatelessWidget {
  const CommercialBillingPeriod({super.key, required this.locale, required this.annual, required this.onChanged});
  final String locale;
  final bool annual;
  final ValueChanged<bool> onChanged;

  @override
  Widget build(BuildContext context) => Align(
    alignment: Alignment.centerRight,
    child: Directionality(
      textDirection: TextDirection.ltr,
      child: Semantics(
        label: commercialBillingLabel(locale, 'period'),
        container: true,
        child: Material(
          type: MaterialType.transparency,
          child: Wrap(
            spacing: 4,
            children: [
              for (final year in [false, true])
                ChoiceChip(
                  key: ValueKey(year ? 'billing-year' : 'billing-month'),
                  label: Text(commercialBillingLabel(locale, year ? 'annual' : 'monthly')),
                  selected: annual == year,
                  onSelected: (_) => onChanged(year),
                ),
            ],
          ),
        ),
      ),
    ),
  );
}
