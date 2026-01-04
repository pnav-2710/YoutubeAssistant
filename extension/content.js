// 1. SETUP UI
const panel = document.createElement("div");
panel.id = "my-context-panel";
panel.innerHTML = `
    <div class="panel-header">
        <h3>Study Companion</h3>
        <button id="my-context-toggle">✖</button>
    </div>
    
    <div id="concepts-container">
        <p style="color:#666; font-size:12px; text-align:center; margin-top:20px;">
            Analyzing video... concepts will appear here.
        </p>
    </div>

    <div id="chat-section">
        <div id="chat-history">
            <div class="chat-msg chat-bot">Ask me anything about this video!</div>
        </div>
        <div id="chat-input-area">
            <input type="text" id="chat-input" placeholder="Ask a question..." />
            <button id="chat-send">➤</button>
        </div>
    </div>
`;
document.body.appendChild(panel);

// 2. TOGGLE LOGIC
const toggleBtn = document.getElementById("my-context-toggle");
let isOpen = true;
toggleBtn.addEventListener("click", () => {
    isOpen = !isOpen;
    panel.classList.toggle("minimized", !isOpen);
    toggleBtn.innerHTML = isOpen ? "✖" : "☰";
});

// 3. GLOBAL VARIABLES
let contextData = [];
const urlParams = new URLSearchParams(window.location.search);
const videoId = urlParams.get('v');

// 4. FETCH CONCEPTS
if (videoId) {
    fetch(`http://127.0.0.1:8000/analyze?video_id=${videoId}`)
        .then(res => res.json())
        .then(data => {
            if (data.status === "success") {
                contextData = data.data;
                document.getElementById("concepts-container").innerHTML = ""; // Clear "Loading..." text
            }
        })
        .catch(err => console.error("Server Error:", err));
}

// 5. VIDEO SYNC (Concepts appear as they are spoken)
const videoPlayer = document.querySelector('video');
if (videoPlayer) {
    videoPlayer.addEventListener('timeupdate', () => {
        const currentTime = videoPlayer.currentTime;
        
        // Find segment within last 5 seconds
        const activeSegment = contextData.find(item => 
            currentTime >= item.start && currentTime < (item.start + 5)
        );

        if (activeSegment) {
            addConceptCard(activeSegment);
        }
    });
}

// Helper to check if we already showed this card to avoid duplicates
let shownTimestamps = new Set();

function addConceptCard(segment) {
    // Only add if we haven't shown this exact timestamp before
    if (shownTimestamps.has(segment.start)) return;
    
    const container = document.getElementById("concepts-container");
    const term = segment.keywords[0];

    const cardHTML = `
        <div class="card">
            <div class="term-header">
                <span class="term-title">${term}</span>
                <span style="font-size:10px; color:#666">${formatTime(segment.start)}</span>
            </div>
            <div class="def-text">${segment.definition.general}</div>
            <div class="def-text context-def">"${segment.definition.context}"</div>
        </div>
    `;

    // APPEND to bottom (Chronological order: First on top, Newest on bottom)
    // NOTE: If you want First on Top and it STAYS on top, appendChild works perfectly.
    // If you wanted Newest on Top, you would use prepend.
    const tempDiv = document.createElement('div');
    tempDiv.innerHTML = cardHTML;
    container.appendChild(tempDiv.firstElementChild);
    
    // Auto-scroll to show new card
    container.scrollTop = container.scrollHeight;
    
    shownTimestamps.add(segment.start);
}

// 6. CHAT LOGIC
const chatInput = document.getElementById("chat-input");
const chatSend = document.getElementById("chat-send");
const chatHistory = document.getElementById("chat-history");

async function sendMessage() {
    const question = chatInput.value.trim();
    if (!question) return;

    // Add User Message
    addChatMessage(question, "chat-user");
    chatInput.value = "";

    // Show loading...
    const loadingId = "loading-" + Date.now();
    addChatMessage("Thinking...", "chat-bot", loadingId);

    try {
        const response = await fetch("http://127.0.0.1:8000/chat", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ video_id: videoId, question: question })
        });
        const data = await response.json();
        
        // Remove loading and show answer
        document.getElementById(loadingId).remove();
        addChatMessage(data.answer, "chat-bot");

    } catch (err) {
        document.getElementById(loadingId).innerText = "Error connecting to AI.";
    }
}

function addChatMessage(text, className, id=null) {
    const msgDiv = document.createElement("div");
    msgDiv.className = `chat-msg ${className}`;
    msgDiv.innerText = text;
    if (id) msgDiv.id = id;
    chatHistory.appendChild(msgDiv);
    chatHistory.scrollTop = chatHistory.scrollHeight;
}

chatSend.addEventListener("click", sendMessage);
chatInput.addEventListener("keypress", (e) => {
    if (e.key === "Enter") sendMessage();
});

function formatTime(seconds) {
    const date = new Date(0);
    date.setSeconds(seconds);
    return date.toISOString().substr(14, 5);
}