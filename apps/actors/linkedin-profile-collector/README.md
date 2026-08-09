# LinkedIn Profile Collector

This is a local, user-mediated workflow for explicitly supplied LinkedIn profile URLs. When LinkedIn asks for sign-in, the Actor opens a visible Chromium profile on the operator's machine. The operator enters credentials directly in that browser; Noxus never receives or stores a password.

The Actor reads only the visible profile page after sign-in. It does not automate sign-in, solve CAPTCHAs, navigate checkpoints, bypass an auth wall, evade controls, or continue when access is restricted. It is disabled for scheduled/Docker runs because an interactive user session is required.

Use it only with a lawful basis, authorization from the data subject or account owner where required, and compliance with applicable platform terms.
