# EasyPaisa / JazzCash guide for ProNet

## 1. Manual flow (works today, no business needed)
Vercel env vars, then Redeploy:
- `PAYMENT_CURRENCY=pkr`
- `MANUAL_PAY_DETAILS=EasyPaisa: 03XX-XXXXXXX (Account title)|JazzCash: 03XX-XXXXXXX (Account title)|Bank: IBAN ... (Title)`
- `SITE_URL=https://dotprosocial.vercel.app`

User flow: Wallet -> "Pay by EasyPaisa / JazzCash / Bank" -> send money -> enter amount + transaction ID + screenshot.
Admin: /admin/ -> Creator -> Payment orders -> filter "Under review" -> check the screenshot against your EasyPaisa app -> action "Approve selected manual payments". Wallet is credited once; the user gets an alert. "Reject" frees the transaction ID.
Safety built in: one transaction ID can be used only once; max 5 open proofs per user; staff get an alert for each new proof.
Payout to writers: they request a payout from the Creator hub; you pay them from your EasyPaisa by hand.

## 2. Automatic EasyPaisa gateway (needs a merchant account)
EasyPaisa Online Payment Gateway is offered to a business/entity with a live website or app. You need approved merchant credentials (Store ID, Hash Key, and the integration kit for your agreement). Field names, hash order and URLs differ per merchant kit, so the code cannot be written correctly without it. Once you have the kit, send the kit's field list (not the keys) and the gateway can be added like Stripe.

## 3. How to get a merchant account
1. Register on the Easypaisa Merchant Registration Portal (easypaisa.com.pk -> Business -> Online Payment Gateway).
2. Typical documents: CNIC, NTN, business proof (sole proprietor registration/partnership/SECP), business bank account, live website with terms, privacy and refund pages.
3. Sandbox credentials come first for testing, then production after due diligence.
4. JazzCash Merchant and local aggregators work the same way.
Requirements are decided by Easypaisa; confirm with their onboarding team.
