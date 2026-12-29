const form = document.querySelector("#quiz-form");
const topicInput = document.querySelector("#topic");
const clearButton = document.querySelector(".clear-topic");
const startButton = document.querySelector("#start-button");
const demoButton = document.querySelector("#demo-button");
const message = document.querySelector("#form-message");
const quizView = document.querySelector("#quiz-view");
const questionText = document.querySelector("#question-text");
const answerList = document.querySelector("#answer-list");
const feedback = document.querySelector("#answer-feedback");
const nextButton = document.querySelector("#next-button");
const questionCount = document.querySelector("#question-count");
const scoreCount = document.querySelector("#score-count");
const progressBar = document.querySelector("#progress-bar");
const quizTopic = document.querySelector("#quiz-topic");

const demoQuiz = {
  topic: "Fotosintez",
  questions: [
    {
      question: "O‘simliklar fotosintez jarayonida nimani hosil qiladi?",
      options: ["Kislorod va glyukoza", "Azot va suv", "Tuz va oqsil", "Faqat karbonat angidrid"],
      correctIndex: 0,
      explanation: "Fotosintezda o‘simliklar yorug‘lik yordamida suv va karbonat angidriddan glyukoza hosil qiladi, kislorod esa ajralib chiqadi."
    },
    {
      question: "Fotosintez asosan o‘simlik hujayrasining qaysi qismida sodir bo‘ladi?",
      options: ["Yadroda", "Xloroplastda", "Vakuolada", "Hujayra devorida"],
      correctIndex: 1,
      explanation: "Xloroplastlar tarkibidagi xlorofill yorug‘lik energiyasini tutadi va fotosintez shu yerda kechadi."
    },
    {
      question: "Fotosintez uchun zarur energiya manbai qaysi?",
      options: ["Shamol", "Tuproq", "Quyosh nuri", "O‘simlik ildizi"],
      correctIndex: 2,
      explanation: "Quyosh nuri fotosintez uchun energiya beradi. Ildiz esa asosan suv va mineral moddalarni shimadi."
    },
    {
      question: "O‘simlik fotosintezda karbonat angidridni qayerdan oladi?",
      options: ["Tuproqdan", "Havodan", "Ildizdan", "Gulidan"],
      correctIndex: 1,
      explanation: "Barglaridagi mayda teshikchalar orqali o‘simlik havodan karbonat angidridni qabul qiladi."
    },
    {
      question: "Fotosintez natijasida hosil bo‘lgan glyukoza o‘simlikka nima uchun kerak?",
      options: ["O‘sish va energiya olish uchun", "Faqat rangini o‘zgartirish uchun", "Suvni bug‘latish uchun", "Tuproq hosil qilish uchun"],
      correctIndex: 0,
      explanation: "Glyukoza o‘simlik uchun oziqa va energiya manbai bo‘lib, o‘sish va boshqa hayotiy jarayonlarda ishlatiladi."
    }
  ]
};

let activeQuiz;
let currentQuestion = 0;
let score = 0;
let answered = false;

topicInput.addEventListener("input", () => {
  clearButton.hidden = !topicInput.value;
});

clearButton.addEventListener("click", () => {
  topicInput.value = "";
  clearButton.hidden = true;
  topicInput.focus();
});

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  message.textContent = "";
  startButton.disabled = true;
  startButton.querySelector("span").textContent = "Savollar tayyorlanmoqda...";

  try {
    const response = await fetch("/api/quiz", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        topic: topicInput.value,
        grade: document.querySelector("#grade").value,
        language: document.querySelector("#language").value,
        count: Number(new FormData(form).get("count"))
      })
    });
    if (!response.headers.get("content-type")?.includes("application/json")) {
      throw new Error("Python server javobi topilmadi. Loyiha papkasida `python server.py` buyrug‘ini bajaring va http://localhost:3000 manzilini oching.");
    }

    let result;
    try {
      result = await response.json();
    } catch {
      throw new Error("AI server bo‘sh yoki noto‘g‘ri javob qaytardi. `python server.py` bilan qayta ishga tushirib ko‘ring.");
    }
    if (!response.ok) throw new Error(result.error || "Test tuzishda xatolik yuz berdi.");
    startQuiz({ topic: topicInput.value.trim(), ...result });
  } catch (error) {
    message.textContent = error instanceof TypeError
      ? "Python serverga ulanib bo‘lmadi. `python server.py` buyrug‘ini bajaring va http://localhost:3000 manzilini oching."
      : error.message || "Test tuzishda xatolik yuz berdi. Birozdan so‘ng qayta urinib ko‘ring.";
  } finally {
    startButton.disabled = false;
    startButton.querySelector("span").textContent = "Testni boshlash";
  }
});

demoButton.addEventListener("click", () => startQuiz(demoQuiz));
document.querySelector("#new-quiz").addEventListener("click", showForm);
nextButton.addEventListener("click", () => {
  if (!activeQuiz || !answered || nextButton.disabled) return;
  nextButton.disabled = true;
  currentQuestion += 1;
  if (currentQuestion >= activeQuiz.questions.length) showResults();
  else renderQuestion();
});

function startQuiz(quiz) {
  if (!Array.isArray(quiz?.questions) || quiz.questions.length === 0) {
    throw new Error("Test savollari topilmadi. Mavzuni o‘zgartirib qayta urinib ko‘ring.");
  }
  activeQuiz = quiz;
  currentQuestion = 0;
  score = 0;
  answered = false;
  form.hidden = true;
  quizView.hidden = false;
  quizTopic.textContent = quiz.topic;
  renderQuestion();
  document.querySelector("#quiz-panel").scrollIntoView({ behavior: "smooth", block: "center" });
}

function renderQuestion() {
  const question = activeQuiz.questions[currentQuestion];
  if (!question) throw new Error("Savol topilmadi. Yangi test boshlang.");
  answered = false;
  nextButton.disabled = false;
  questionText.textContent = question.question;
  questionCount.textContent = `SAVOL ${currentQuestion + 1} / ${activeQuiz.questions.length}`;
  scoreCount.textContent = `${score} ball`;
  progressBar.style.width = `${(currentQuestion / activeQuiz.questions.length) * 100}%`;
  feedback.hidden = true;
  nextButton.hidden = true;
  nextButton.querySelector("span").textContent = currentQuestion === activeQuiz.questions.length - 1
    ? "Natijani ko‘rish"
    : "Keyingi savol";
  answerList.replaceChildren();

  question.options.forEach((option, index) => {
    const button = document.createElement("button");
    button.className = "answer-option";
    button.type = "button";
    button.innerHTML = `<span class="answer-letter">${String.fromCharCode(65 + index)}</span><span></span>`;
    button.lastElementChild.textContent = option;
    button.addEventListener("click", () => chooseAnswer(index));
    answerList.append(button);
  });
}

function chooseAnswer(selectedIndex) {
  if (answered) return;
  answered = true;
  const question = activeQuiz.questions[currentQuestion];
  const isCorrect = selectedIndex === question.correctIndex;
  if (isCorrect) score += 1;

  [...answerList.children].forEach((button, index) => {
    button.disabled = true;
    if (index === question.correctIndex) button.classList.add("is-correct");
    else if (index === selectedIndex) button.classList.add("is-wrong");
  });

  feedback.hidden = false;
  feedback.classList.toggle("is-wrong", !isCorrect);
  feedback.replaceChildren();
  const heading = document.createElement("strong");
  heading.textContent = isCorrect ? "To‘g‘ri javob! Barakalla." : "Bu safar to‘g‘ri kelmadi — birga tushunib olamiz.";
  feedback.append(heading, document.createTextNode(question.explanation));
  scoreCount.textContent = `${score} ball`;
  nextButton.hidden = false;
}

function showResults() {
  progressBar.style.width = "100%";
  questionCount.textContent = "TEST YAKUNLANDI";
  scoreCount.textContent = `${score} / ${activeQuiz.questions.length}`;
  questionText.hidden = true;
  answerList.hidden = true;
  feedback.hidden = true;
  nextButton.hidden = true;

  const percentage = Math.round((score / activeQuiz.questions.length) * 100);
  const result = document.createElement("div");
  result.className = "result-card";
  result.innerHTML = `<div class="result-icon">${percentage >= 80 ? "🌟" : "🌱"}</div><h3></h3><p></p><button class="primary-button" type="button"><span>Yana o‘rganish</span><span class="button-arrow">↗</span></button>`;
  result.querySelector("h3").textContent = percentage >= 80 ? "Ajoyib natija!" : "Yaxshi harakat!";
  result.querySelector("p").textContent = `${activeQuiz.questions.length} ta savoldan ${score} tasiga to‘g‘ri javob berdingiz. Har bir mashq sizni oldinga olib boradi.`;
  result.querySelector("button").addEventListener("click", showForm);
  answerList.after(result);
}

function showForm() {
  const result = document.querySelector(".result-card");
  if (result) result.remove();
  questionText.hidden = false;
  answerList.hidden = false;
  quizView.hidden = true;
  form.hidden = false;
  message.textContent = "";
  topicInput.focus();
}
