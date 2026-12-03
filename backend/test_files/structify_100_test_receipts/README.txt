100 synthetic purchase receipts; not real transactions.
80 digital, 10 scanned (image only), 10 hybrid (native heading/date + image body).
95 eligible, 5 needs_review (missing currency).
Expected eligible totals by currency: {'INR': Decimal('57240.00'), 'USD': Decimal('12357.50')}
For restart test use receipt_001_digital.pdf. For duplicate retry re-upload that same exact file. For queue tests use mocked Gemini responses based on expected_results.csv.
No guarantee that OCR or Gemini will recover every field; compare output against CSV.
