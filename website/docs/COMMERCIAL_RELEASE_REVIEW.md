# Commercial website V2: release review (11 December 2026)

This is internal release documentation, not a legal compliance certification or public privacy notice. The website uses Astro static output on Cloudflare Workers Static Assets. No production deployment, dashboard changes, mailbox test or engineering-branch integration is implied.

## Scope and decisions

- Keep the public site and separately evolving fleet/engine engineering branches distinct.
- Retain the email-based enquiry path for this release. It opens an editable email in the visitor's own application; there is no server-side form, enquiry database or automatic send. The page includes a direct email fallback and discourages sending personal data about patients or residents.
- Confirm the actual recipient mailbox, routing providers and delivery by sending a controlled test from an external account and checking receipt. Do not claim that opening an email means an enquiry was delivered.
- Do not initialise PostHog or Sentry in the default public build. Existing provider projects and secrets are unchanged. The two explicit diagnostic flags are for controlled, approved environments only, not an alternative to consent or privacy review. Session replay is disabled even in a diagnostic build. Do not enable these flags on production without review.
- Vite source maps are disabled, and the static asset header file adds nosniff and strict-origin-when-cross-origin referrer policy. No blanket frame restriction is introduced, preserving existing player/OBS embedding. Preview-version URLs are marked noindex; this is not access control.
- Check Cloudflare account-level analytics, injected scripts, logs, caching and security rules separately: a source audit cannot establish these dashboard settings.

## Dependency and build checks

The existing lock resolved Astro 7.3.2 and returned 14 npm audit advisories (7 moderate, 7 high). A semver-compatible audit update resolved Astro 7.5.0 and Vite 8.4.2. After a clean npm ci on Linux, the audit reports 8 moderate, 0 high, 0 critical. Residual advisories relate to Astro/SVGO/CSS parsing and Sentry's bundler/glob dependencies. Do not use npm audit fix --force: suggested Astro downgrade to 5.x is outside the current range. Review residual advisories and package updates before future releases. Windows optional native package entries are preserved in the lock; Windows build verification remains necessary.

## Commercial enquiry notice: confirmed facts and information to verify before publication

- Controller: Keystone Mere Ltd; business enquiry/privacy contact: ben@keystonemere.com.
- Purpose: respond to and assess pilot or integration requests, using business contact details and project information voluntarily sent by email.
- Proposed basis: legitimate interest in responding to and evaluating business enquiries; verify the lawful basis and assessment before publishing.
- Google email services are confirmed; verify exact Gmail/Workspace account type, any additional routing providers, locations/international transfer arrangements, access controls and deletion practice. Do not assume that a provider’s public privacy policy alone establishes the contractual safeguards applicable to this account.
- Founder confirmed Google email services and a 12-month retention period for unsuccessful enquiries (11 December 2026). Implement a manual review/deletion process after last meaningful contact, with documented legal exceptions. Active customer records have a separate retention assessment.
- Confirm hosting/log data and applicable retention. Explain the applicable individual rights and ICO complaint route in the final notice. Existing legacy tools may save settings locally; inventory those behaviours before making site-wide assertions.
- No patient or resident personal data should be collected by the commercial enquiry path. No clinical outcome is promised.
- ICO right-to-be-informed and PECR guidance provide the review baseline; this is not a substitute for checking actual processing.
  https://ico.org.uk/for-organisations/uk-gdpr-guidance-and-resources/individual-rights/individual-rights/right-to-be-informed/
  https://ico.org.uk/for-organisations/direct-marketing-and-privacy-and-electronic-communications/guidance-on-the-use-of-storage-and-access-technologies/what-are-the-pecr-rules/

## Release gate

1. Verify all routes and build from a clean lock on Windows and Cloudflare, including player, demos and Studio.
2. Confirm real email delivery, approved enquiry privacy notice, verified transfer mechanisms, broader website privacy/hosting disclosure, and implemented retention arrangements, and Cloudflare dashboard-level privacy/security settings.
3. Review outstanding moderate advisories and document acceptance or remediation. Confirm the deployed static asset headers.
4. Approve the unique Cloudflare version matching the reviewed Git commit; record active production version/rollback target before promotion.
5. Smoke-test public domain directly after promotion. Retain the previous version for immediate rollback if needed.

## Local verification results

- Clean npm ci --ignore-scripts, then npm run build: 45 pages including the new scoped enquiry privacy notice.
- No generated .map files or files with known sensitive configuration/database/key extensions in dist.
- Build with placeholder PostHog token/host but without diagnostic flags: no PostHog bootstrap or Sentry ingestion DSN in client HTML/JS.
- Nine commercial pages checked for local links/assets, canonical metadata and overflow at 1440, 1024, 390 and 320px.
- All five sector-specific email links resolve to the intended recipient and populate the expected industry; unrecognised input falls back to the generic enquiry.
- Engine integration CTA, demo start/stop/focus and eight legacy route smoke tests passed.
- Browser checks observed no attempted third-party requests on the tested routes. This is a local static-output test; actual Cloudflare-injected scripts, HTTP headers and mailbox delivery still require deployment/account verification.
