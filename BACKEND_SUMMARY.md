## **CV Builder Backend Summary**

### **How the Flow Works End-to-End**

1. **User registers** at `/register` → password hashed with bcrypt → stored in `Users` table
2. **User logs in** at `/login` → email/password validated → Flask session established
3. **User creates chat** at `/dashboard/chat/new` → new `Conversations` row created with UUID
4. **User sends message** at `/dashboard/chat/send` → message saved to `Messages` table
5. **Backend invokes LLM** (NVIDIA Qwen) with conversation history + system instructions
6. **LLM extracts CV data** → calls tools (e.g., `add\_cv\_data`) as JSON → agent dispatches to database
7. **Agent loops** up to 8 times if LLM needs to call multiple tools (collect more info, refine, etc.)
8. **Final response** → saved to `Messages` table → returned to frontend
9. **User requests CV** → `/cv/preview` or `/cv/download` → template filled with user data → rendered as HTML or PDF


---


**How User Chat Input is Processed**
---

**Request:** `POST /dashboard/chat/send`

```json
{"message": "I worked as a Python engineer at Google for 5 years", "conv\_id": "uuid"}
```

**Backend Process:**

1. Save user message to `Messages` table (role='user')
2. Load last 10 messages from conversation history
3. Build LLM messages array:

   * System role: detailed CV agent instructions (explains tools, formats, guidelines)
   * User/assistant history: prior conversation turns
   * Current user message
4. Call NVIDIA API with `tools` parameter + model name from env `NVIDIA\_MODEL` (default: `qwen/qwen3-next-80b-a3b-instruct`)
5. **If LLM returns tool\_calls:**

   * Parse `{"tool": "add\_cv\_data", "args": {"table": "Experience", "detail": "Python Engineer | Google | 2019 | 2024 | ..."}}` JSON
   * Call `dispatch\_tool\_call()` → executes SQL INSERT/UPDATE/DELETE
   * Send tool result back to LLM
   * Loop until LLM stops requesting tools (max 8 iterations)
6. **If LLM returns plain text:**

   * Save as assistant message
   * Return reply to frontend

**Response:**

```json
{"reply": "Great! I've saved your Google experience...", "conv\_id": "uuid", "is\_new\_conv": false}
```

\---

### **How CV Data is Extracted \& Saved**

**Extraction Mechanism:**

* LLM reads system prompt detailing exact pipe-separated formats for each section
* Example: Experience = `"Role | Company | StartDate | EndDate | Achievement1 | Achievement2 | Achievement3 | Skill1,Skill2,Skill3"`
* Example: Education (Uni) = `"UniversityName | StartYear | EndYear | Degree | Grade | FYPTitle | FYPDescription | RelevantModules"`

**Tool Call Example:**

```json
{
  "tool": "add\_cv\_data",
  "args": {
    "table": "Experience",
    "detail": "Software Engineer | Google | June 2022 | Present | Built REST APIs using Python | Led team of 3 | Reduced load time by 40% | Python, Django, PostgreSQL"
  }
}
```

**Storage:**

* Data stored in `Experience` table with normalized columns: `role`, `company`, `start\_date`, `end\_date`, `point\_1`, `point\_2`, `point\_3`, `skills` (JSON)
* Helper functions `\_apply\_experience()` parse pipe string → columns
* Helper functions `\_serialize()` parse columns → pipe string (for LLM)
* Each row linked to `user\_id` (FK) and optionally `conv\_id` (FK)

**All CV Tables:**

* `Experience` → work history
* `Education` → university + school
* `Projects` → portfolio projects
* `ActivitiesAndInterests` → skills (rows 1-4) + interests (rows 5-7)
* `References` → professional references

\---

### **How CV Data is Retrieved**

**Route:** `GET /cv/preview?conv\_id=uuid` (optional conv\_id filter)

**Process:**

1. Call `\_build\_data(user\_id, conv\_id)` in cv\_builder.py
2. Query `Users` for personal info (name, email, phone, linkedin, summary)
3. Query `Experience`, `Education`, etc. for user\_id, optionally filter by conv\_id
4. Parse pipe-separated data from database → normalized dict:

```python
   {
     'FULL\_NAME': 'John Doe',
     'EMAIL': 'john@example.com',
     'EXP\_1\_ROLE': 'Software Engineer',
     'EXP\_1\_COMPANY': 'Google',
     'EXP\_1\_POINT\_1': 'Built REST APIs',
     ...
   }
   ```

5. Compute visibility styles (show/hide sections based on data presence)
6. Replace `{{KEY}}` placeholders in HTML template with values
7. Return filled HTML

**Filtering by Conversation:**

* If `conv\_id` provided, only data linked to that conversation is included
* Allows viewing CV as it was built in a specific chat session

\---

### **How PDF is Generated**

**Route:** `GET /cv/download?conv\_id=uuid`

**Process:**

1. Same as `/cv/preview` → get filled HTML
2. Pass to WeasyPrint:

```python
   pdf\_bytes = HTML(string=filled\_html, base\_url=TEMPLATE\_PATH.parent).write\_pdf()
   ```

3. Stream as file attachment with filename: `{username}\_CV.pdf`
4. MIME type: `application/pdf`

**Rendering Engine:** WeasyPrint (CSS3 layout → PDF)

\---

### **How Frontend Communicates with Backend**

**Protocol:** JSON over HTTP with session cookies or HTTP Basic Auth

**Authentication:**

* **Session Cookie:** From Flask-Login after `/login` → persists across requests
* **HTTP Basic Auth:** Added for Swagger/API testing

  * Format: `Authorization: Basic base64(email:password)`
  * Flask-Login request loader decodes and validates

**Protected Endpoints:**
All require `@login\_required` decorator. If not authenticated:

* Browser: redirects to `/login`
* API (JSON): returns 401 with `{"error": "Login required"}`

**Example Request:**

```javascript
// Vanilla JS
fetch('/dashboard/chat/send', {
  method: 'POST',
  credentials: 'include',  // send session cookie
  headers: {'Content-Type': 'application/json'},
  body: JSON.stringify({message: "...", conv\_id: "..."})
})
.then(r => r.json())
.then(data => console.log(data.reply))
```

\---

## **API Endpoints \& Their Functions**

|Method|Route|Purpose|Protected|Status|
|-|-|-|-|-|
|POST|`/register`|Create new account|❌|✅|
|POST|`/login`|Authenticate user|❌|✅|
|GET|`/logout`|Clear session|✅|✅|
|POST|`/profile/update`|Update name, email, phone, address, linkedin, summary|✅|✅|
|POST|`/dashboard/chat/new`|Create new conversation|✅|✅|
|POST|`/dashboard/chat/send`|Send message, invoke LLM agent|✅|✅|
|GET|`/dashboard/chat/history`|Fetch messages from conversation|✅|✅|
|PATCH|`/dashboard/chat/{conv\_id}/rename`|Rename conversation title|✅|✅|
|DELETE|`/dashboard/chat/{conv\_id}/delete`|Delete conversation + messages|✅|✅|
|GET|`/dashboard/chat/has\_cv`|Check if user has CV data (any section)|✅|✅|
|GET|`/cv/preview`|Render CV as HTML (optional `conv\_id` param)|✅|✅|
|GET|`/cv/download`|Download CV as PDF (optional `conv\_id` param)|✅|✅|

\---

## **What's Already Working**

✅ **User Authentication:**

* Email/password registration with bcrypt hashing
* Session-based login
* HTTP Basic Auth for API testing

✅ **Chat System:**

* Conversation creation \& management
* Message history retrieval (last 10 by default)
* Conversation renaming \& deletion

✅ **LLM Agent Integration:**

* Tool-calling support (native OpenAI format)
* Fallback to regex parsing if tools fail
* Loop limit: max 8 tool calls per request

✅ **CV Data CRUD:**

* All 6 tools fully functional (get\_personal\_info, upsert\_personal\_info, get\_cv\_data, add\_cv\_data, update\_cv\_data, delete\_cv\_data)
* Data stored in 5 tables (Experience, Education, Projects, ActivitiesAndInterests, References)
* Pipe-separated format ↔ database columns parsing

✅ **CV Rendering \& Export:**

* HTML template filling with dynamic data
* PDF generation via WeasyPrint
* Optional conversation-scoped filtering

✅ **Database:**

* PostgreSQL with proper FK relationships
* UUID primary keys
* Timestamps on all tables
* Flask-Migrate for migrations

✅ **API Documentation:**

* Swagger UI at `/api/docs`
* Authorize button with HTTP Basic Auth support
* Full OpenAPI 3.0.3 spec with examples

\---

## **What's Temporary or Incomplete**

⚠️ **LLM Integration:**

* Hardcoded to NVIDIA API (via OpenAI client)
* Only works with compatible models (default: Qwen)
* Fallback parsing may miss edge cases
* No streaming SSE endpoint in use (code exists but not wired to UI)

⚠️ **Error Handling:**

* Basic 4xx/5xx responses
* Could be more granular (e.g., "Email already exists" vs generic 400)
* Logging exists but minimal

⚠️ **Rate Limiting:**

* No built-in protection against abuse
* Unlimited LLM API calls per user
* Could add Flask-Limiter if needed

\---

## **Testing Endpoints with Swagger**

1. **Open** `/api/docs` in browser
2. **Click Authorize** button (top-right)
3. **Select Basic Auth:**

   * Username: `your-email@example.com`
   * Password: `your-account-password`
4. **Click Authorize** then **Close**
5. **Try any endpoint:** expand it, click "Try it out", enter parameters, click Execute

**Example:** Test `/dashboard/chat/has\_cv`

* No parameters
* Click Execute
* See response: `{"has\_cv": true}` or `{"has\_cv": false}`

\---

## **Environment Variables Required**

```env
# Database
SQLALCHEMY\_DATABASE\_URL=postgresql://user:pass@localhost:5432/cv\_builder

# LLM
NVIDIA\_API\_KEY=nvapi-xxxxx  # NVIDIA API key
NVIDIA\_MODEL=qwen/qwen3-next-80b-a3b-instruct  # default model

# Flask
SECRET\_KEY=your-secret-key-here
FLASK\_ENV=development

# OAuth (optional, for Google login)
GOOGLE\_CLIENT\_ID=xxx
GOOGLE\_CLIENT\_SECRET=yyy

# Agent settings (optional)
AGENT\_HISTORY\_LIMIT=10  # how many past messages to include
AGENT\_USE\_NATIVE\_TOOLS=true  # use native tool\_calls vs fallback parsing
```

\---

## **Database Tables \& Relationships**

```
Users
├── id (UUID, PK)
├── username, email (unique)
├── password\_hash (bcrypt)
├── name, phone, address, linkedin, summary
├── provider\_id (for OAuth, nullable)
├── 1 → ∞ Conversations
├── 1 → ∞ Experience
├── 1 → ∞ Education
├── 1 → ∞ Projects
├── 1 → ∞ ActivitiesAndInterests
└── 1 → ∞ References

Conversations
├── id (UUID, PK)
├── user\_id (FK → Users)
├── title (default: "New Chat")
├── created\_at, updated\_at
└── 1 → ∞ Messages

Messages
├── id (UUID, PK)
├── conv\_id (FK → Conversations)
├── timestamp
├── role ('user' or 'assistant')
└── detail (text content)

Experience, Education, Projects, ActivitiesAndInterests, References
├── id (UUID, PK)
├── user\_id (FK → Users)
├── conv\_id (FK → Conversations, nullable)
├── detail (pipe-separated text)
├── ...parsed columns (role, company, start\_date, etc.)
├── created\_at, updated\_at
```


---


**Summary: Current State**
---

|Component|Status|Notes|
|-|-|-|
|User Auth|✅ Complete|Email/password + Basic Auth|
|Chat System|✅ Complete|Conversations, history, CRUD|
|LLM Agent|✅ Complete|Tool-calling with 6 CRUD tools|
|CV Data Storage|✅ Complete|Experience, Education, Projects, Activities, References|
|CV Rendering|✅ Complete|HTML template filling|
|PDF Export|✅ Complete|WeasyPrint integration|
|Database|✅ Complete|PostgreSQL, proper schema|
|API Endpoints|✅ Complete|All 12 routes functional|
|API Docs|✅ Complete|Swagger UI at `/api/docs` with Authorize|
|Error Handling|⚠️ Basic|Works but could be more granular|
|Production Ready|⚠️ Partial|Works locally; needs hardening (rate limit, SSL, etc.)|




The backend is **fully functional** for the core use case: users can register, log in, chat with an AI to build their CV, and export it as HTML/PDF. The only true gaps are production-hardening and optional OAuth setup.


