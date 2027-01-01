# Check a student record in web chat

This page is for a student who asks the assistant about their own records, and for a developer who wants to try the student portal card. [How it works](../features/student-portal-sign-in.md) and [Access and privacy](../features/student-portal-privacy.md) have the details. An [older walkthrough](../archive/architecture.html#timetable) shows the way through the program.

Without an account you can [try it with a made-up student](run-locally.md#try-the-private-cards-without-an-account). Each question to Gemini is **paid**.

**"How many credits do I still need to graduate?"**

1. Ask the question in the chat. A card for the student portal opens below the answer. With `@학생포털` in front of the question it opens at once.
2. Check the report that Gemini suggests, usually **졸업 → 학업성적사정표**.
3. Choose **로그인하고 내 기록 확인하기**. Sign in to the university in the temporary browser inside the chat. Never put your password in a message.
4. When BUFS confirms the sign-in, the display closes. The agent follows the [selected report guide](../features/student-portal-menus.md#reading-a-graduation-audit). Open **확인한 기록** below the answer to check the cited rows.
5. You can write the next private question in the chat box during the sign-in or the lookup. Send it when the answer arrives. **연결 해제** removes the private draft and brings back what you wrote in the normal chat before.

![A fictional report showing 22 credits left.](../archive/block-6/web-answer.png)

You can also ask about a class, even if you don't know its full name: **"What's Professor Michael's English speaking class like?"** If several classes fit, choose one or answer in your own words. The answer then comes from that class's syllabus.

**"Did my tuition payment go through?"** The assistant can look at your payment confirmation, instalment bill and dormitory bill, and explain the payment periods. It never sees the account to pay into. You see that on the BUFS page. If your bill is 0원, you register by pressing 등록신청 on 등록금고지서 yourself. The assistant can open that page with you.

**"What can I apply for right now?"** The assistant opens the application pages one by one, only reads them, and lists which are open and until when. Pick one, and it fills in the form with you. Looking at all of them takes a few minutes.

**"Can I graduate early, or postpone my degree?"** The assistant explains the rules, says whether applications are open and shows the status of your own request. It can fill in the request with you, and you press 신청 yourself. The guide says that a request to postpone the degree cannot be cancelled, so read the rules first.

**"Has my TOPIK scholarship been paid?"** The assistant can read the payment status, amount and date. It never sees your bank, account number or the name on the account. It can also explain exchange programmes and teacher training. Dormitory acceptance and your room are on 지원서접수내역관리. The assistant opens that page for you alone and never reads it.

**"Can you help me apply for a leave of absence?"** The assistant can fill in any application form of the portal with you while it is open, such as 휴·복학, 장학, 근로, 공인결석계, 제 2전공, 수업평가 or a survey. After an answer about how to apply, press **신청서 함께 작성하기** to start. It shows the questions, you answer in your own words, and it enters only what you said. Then a window with the real BUFS page opens in front of the chat, with everything filled in. Check it, add what only you can enter, and press 신청 or 저장 there yourself. Nothing is sent before that.

- **Private details.** Type your bank account, contact and family details in the window yourself. The assistant does not see them.
- **Files.** Press the file button of the page. Your own device asks which file to use, and the file goes only into the BUFS page.
- **Changes.** Press **채팅으로 돌아가기** and say what should change. The page stays as it is.
- **Afterwards.** Press **결과 확인하기**. The assistant reads what the page says now and tells you whether it was saved.
- **Limits.** Address search, identity checks and payments that open a window of another company do not work in the private browser. Use the BUFS portal in your own browser for those. If you have signed in in a window of your own Chrome, they work there.

**"I want to change my address."** The assistant opens any page of the portal in the same window for you alone, also one that it never reads itself. Under an answer you can press **학생포털 화면으로 보기** to see the page the answer came from.

**"I need my certificate of tuition payment."** When a lookup ends on a printed document, **이 문서 PDF로 받기** below the answer makes a PDF and saves it on your device.

Open **조회 옵션** for two other ways. **로그인만 하기** stops after the sign-in, before anything is read. **항목 먼저 확인하기** lets you choose the rows before Gemini gets them. If the sign-in takes long, **로그인 확인** checks it again. You can also type in some lines of a report yourself.

The connection ends after 15 minutes without use and after one hour in all. The page tells you when five minutes are left.

Use this only on a server that you trust. The server runs the browser and passes on the picture, your input and your files. The first question is saved in your chat. The private answers are not. **연결 해제** cannot take back what Gemini already got.
