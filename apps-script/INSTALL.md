# Install Clutch Clips email reports

Install this as a standalone Google Apps Script project under **clipitup2655@gmail.com**.
It is free and does not need a web app deployment.

The owner receives **one consolidated email per day**, around 20:00–21:00 JST.
Monday's daily email also contains the weekly summary. The six-hour milestone check saves
milestones for the next daily email and does not send its own email.

## Install

1. In the browser, switch to the Google account **clipitup2655@gmail.com**. Check the profile
   icon in the top-right corner to confirm the account.
2. Open **https://script.google.com/home** and click **New project**.
3. Click **Untitled project** at the top, rename it to **Clutch Clips Reports**, and click **Rename**.
4. In the left sidebar, click the gear icon **Project Settings**. Under **General settings**,
   check **Show "appsscript.json" manifest file in editor**. If a time zone setting is shown,
   use **(GMT+09:00) Tokyo**.
5. Click **Editor** (the \`< >\` icon) in the left sidebar.
6. Under **Files**, click **Code.gs**. Select all existing text and replace it with the entire
   contents of \`/workspace/autoclip/apps-script/Code.gs\`. Press **Ctrl+S** (Mac: **Cmd+S**).
7. Under **Files**, click **appsscript.json**. Replace its entire contents with
   \`/workspace/autoclip/apps-script/appsscript.json\`. Save with **Ctrl+S** / **Cmd+S**, or click
   the save icon above the editor.
8. In **Editor**, look at **Services** in the left sidebar. The manifest should already have added
   **YouTube API** and **YouTube Analytics API**. If either is missing:
   - Click the **+** next to **Services**.
   - Select **YouTube Data API**, choose **v3**, leave the identifier as **YouTube**, and click **Add**.
   - Click **+** again, select **YouTube Analytics API**, choose **v2**, leave the identifier as
     **YouTubeAnalytics**, and click **Add**.
   - Save the project.
9. Open **Code.gs**. In the toolbar above the editor, open the function dropdown (it may say
   **addActionItem** or another function) and select **setup**.
10. Click **Run**. The first run asks for authorization:
    - Click **Review permissions**.
    - Choose **clipitup2655@gmail.com**. If Google shows a separate brand-channel choice, choose
      the main **clipitup2655@gmail.com** account; the script reads the Clutch Clips Gaming channel
      by its fixed channel ID.
    - If Google says **Google hasn't verified this app**, click **Advanced**, then
      **Go to Clutch Clips Reports (unsafe)**. This is the project's own private script.
    - On the permissions page, check **Select all**, then click **Continue** or **Allow**.
    - If the script does not start automatically after granting access, select **setup** and click **Run**.
11. Wait for **Execution completed** in the Execution log at the bottom.
12. Click the alarm-clock icon **Triggers** in the left sidebar. Confirm there are exactly two
    triggers:
    - **dailyReport** — time-driven, daily, around 8 PM in Asia/Tokyo.
    - **milestoneCheck** — time-driven, every 6 hours.
    There should be no separate weekly trigger.
13. Open Gmail for **clipitup2655@gmail.com** and confirm the first daily report arrived.
    It starts with **Action required**, **Milestone**, and **Money to collect**.
    Check Spam if it is not in the inbox; if it is in Spam, click **Report not spam**.

No web app or API deployment is needed. Leave the manifest's default Google Cloud project unchanged.

## Managing action items

The first run seeds one action item: create a GitHub account. Once the owner has created it,
remove that item so later reports stop asking.

The Apps Script editor cannot pass arguments to a function. The simplest way to edit items is:

1. Click **Project Settings** (gear icon).
2. Scroll to **Script Properties** and find **ACTION_ITEMS**. Click **Edit script properties**.
3. Replace the value of **ACTION_ITEMS** with a JSON list, for example:

   \`[{"title":"Create GitHub account (1 minute)","link":"https://github.com/signup","steps":["Tap Continue with Google","Choose clipitup2655@gmail.com","Username: clutchclipsgaming","Skip plan/survey screens — no card or phone needed"]}]\`

   Set it to **[]** when nothing is open.
4. Click **Save script properties**.

From code, use:
- \`addActionItem(title, link, steps)\` to add or replace an item.
- \`clearActionItem("Create GitHub account (1 minute)")\` to remove it.

To clear the GitHub item by running a function from the editor, temporarily add this at the end
of **Code.gs**, save, select **clearGitHubAction**, and click **Run**. Then delete the temporary
function and save again:

\`\`\`javascript
function clearGitHubAction() {
  clearActionItem('Create GitHub account (1 minute)');
}
\`\`\`

**sendActionEmail(title, link, steps)** sends an immediate email with a button. Use it only for
genuinely urgent one-offs. Scheduled triggers never call it.

## Updating, stopping, and troubleshooting

- To update the code, replace **Code.gs** and save. Existing triggers keep running.
- Rerunning **setup** recreates the two triggers without duplicating them. It preserves history
  and previously cleared action items. It sends the initial daily email only if today's report
  has not already been sent.
- An initial or manual report does not cancel that day's scheduled evening report. The scheduled
  evening report is sent only once per day.
  Running **dailyReport** manually sends an additional report, so do not run it just to test.
- **weeklySummary** only writes a preview to the execution log. It does not send an email.
- To stop reports, select **stopReporting** and click **Run**, or delete the triggers on the
  **Triggers** page.
- For errors, open **Executions** in the left sidebar. Minor errors are included in the next
  daily email. If the daily report itself fails, a separate error email is sent at most once a day.
- If an execution says a service is missing, repeat step 8. If it says authorization is missing,
  run **setup** again and grant all requested permissions.
- YouTube Analytics can be unavailable when the authorization is for the main account rather
  than the brand channel. Reports continue using lifetime views and label that fallback.
- Content Rewards has no API. The script reads its emails and uses YouTube views for estimates.
  The actual withdrawable balance is always the one shown at
  https://contentrewards.com/c/earnings.
- From February 1, 2027, YouTube requires new creators to have 1,000 subscribers and 20 million
  qualified Shorts views in 90 days for ad revenue (previously 10 million). The script switches
  automatically and still reports the earlier 10 million milestone. Fan funding remains at
  500 subscribers and 3 million Shorts views.
- Do not delete the saved Script Properties unless you want to reset the report history.

## Submission alerts

For an already working installation, replace Code.gs with the full local Code.gs, save, select **installSubmitTrigger**, and click **Run** once. Do not rerun setup. This adds a 5-minute trigger without changing the existing daily and milestone triggers.
