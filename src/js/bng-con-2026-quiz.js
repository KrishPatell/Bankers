(function () {
  "use strict";

  function initQuiz() {
    var app = document.querySelector("[data-bng-quiz]");
    if (!app) return;

    var configUrl = app.getAttribute("data-config-url");
    var startPanel = app.querySelector("[data-quiz-start]");
    var startButton = app.querySelector("[data-quiz-start-button]");
    var playPanel = app.querySelector("[data-quiz-play]");
    var resultPanel = app.querySelector("[data-quiz-result]");
    var questionWrap = app.querySelector("[data-quiz-question-wrap]");
    var questionNumber = app.querySelector("[data-quiz-question-number]");
    var questionText = app.querySelector("[data-quiz-question]");
    var options = app.querySelector("[data-quiz-options]");
    var progress = app.querySelector("[data-quiz-progress]");
    var progressCategory = app.querySelector("[data-quiz-category]");
    var progressBar = app.querySelector("[data-quiz-progress-bar]");
    var previousButton = app.querySelector("[data-quiz-previous]");
    var nextButton = app.querySelector("[data-quiz-next]");
    var submitButton = app.querySelector("[data-quiz-submit]");
    var scoreText = app.querySelector("[data-quiz-score]");
    var summary = app.querySelector("[data-quiz-summary]");
    var review = app.querySelector("[data-quiz-review]");
    var retakeButton = app.querySelector("[data-quiz-retake]");
    var config = null;
    var state = { currentIndex: 0, answers: [], submitted: false };

    function setPanel(panel, visible) {
      if (panel) panel.hidden = !visible;
    }

    function createElement(tag, className, text) {
      var element = document.createElement(tag);
      if (className) element.className = className;
      if (text !== undefined) element.textContent = text;
      return element;
    }

    function getSelectedAnswer() {
      return state.answers[state.currentIndex];
    }

    function animateQuestion(render) {
      questionWrap.classList.add("is-changing");
      window.setTimeout(function () {
        render();
        window.requestAnimationFrame(function () {
          questionWrap.classList.remove("is-changing");
        });
      }, 120);
    }

    function renderQuestion() {
      var question = config.questions[state.currentIndex];
      var total = config.questions.length;
      var selected = getSelectedAnswer();
      var lastQuestion = state.currentIndex === total - 1;

      progress.textContent = "Question " + (state.currentIndex + 1) + " of " + total;
      progressCategory.textContent = config.category;
      progressBar.style.width = (((state.currentIndex + 1) / total) * 100) + "%";
      progressBar.setAttribute("aria-valuenow", String(state.currentIndex + 1));
      questionNumber.textContent = "Question " + (state.currentIndex + 1);
      questionText.textContent = question.question;
      options.textContent = "";
      options.setAttribute("aria-label", question.question);

      question.options.forEach(function (option) {
        var button = createElement("button", "conference-quiz-option");
        var label = createElement("span", "conference-quiz-option-label", option.id);
        var copy = createElement("span", "conference-quiz-option-copy", option.text);
        button.type = "button";
        button.setAttribute("role", "radio");
        button.setAttribute("aria-checked", selected === option.id ? "true" : "false");
        button.setAttribute("data-option-id", option.id);
        button.appendChild(label);
        button.appendChild(copy);
        if (selected === option.id) button.classList.add("is-selected");
        options.appendChild(button);
      });

      previousButton.disabled = state.currentIndex === 0;
      nextButton.hidden = lastQuestion;
      submitButton.hidden = !lastQuestion;
    }

    function showQuestion() {
      animateQuestion(renderQuestion);
    }

    function showStart() {
      setPanel(startPanel, true);
      setPanel(playPanel, false);
      setPanel(resultPanel, false);
    }

    function showPlay() {
      setPanel(startPanel, false);
      setPanel(playPanel, true);
      setPanel(resultPanel, false);
      renderQuestion();
    }

    function renderReview() {
      var score = 0;
      var total = config.questions.length;
      review.textContent = "";

      config.questions.forEach(function (question, index) {
        var answer = state.answers[index];
        var correct = answer === question.correctOption;
        if (correct) score += 1;

        var item = createElement("article", "conference-quiz-review-item " + (correct ? "is-correct" : "is-incorrect"));
        var heading = createElement("h4", "conference-quiz-review-question", "Question " + (index + 1) + ": " + question.question);
        var result = createElement("p", "conference-quiz-review-result", correct ? "Correct" : "Incorrect");
        var answerText = question.options.find(function (option) { return option.id === answer; });
        var correctText = question.options.find(function (option) { return option.id === question.correctOption; });
        var details = createElement("p", "conference-quiz-review-details");
        details.appendChild(document.createTextNode("Your answer: " + (answerText ? answerText.id + ". " + answerText.text : "Not answered") + " · Correct answer: " + correctText.id + ". " + correctText.text));
        var explanation = createElement("p", "conference-quiz-review-explanation", question.explanation);
        item.appendChild(heading);
        item.appendChild(result);
        item.appendChild(details);
        item.appendChild(explanation);
        review.appendChild(item);
      });

      var incorrect = total - score;
      var percentage = Math.round((score / total) * 100);
      scoreText.textContent = "Your Score: " + score + "/" + total;
      summary.textContent = "Correct: " + score + " · Incorrect: " + incorrect + " · Percentage: " + percentage + "%";
    }

    function submitQuiz() {
      state.submitted = true;
      renderReview();
      setPanel(startPanel, false);
      setPanel(playPanel, false);
      setPanel(resultPanel, true);
    }

    function resetQuiz() {
      state.currentIndex = 0;
      state.answers = config.questions.map(function () { return null; });
      state.submitted = false;
      showPlay();
    }

    function showError() {
      startPanel.textContent = "";
      startPanel.appendChild(createElement("p", "conference-quiz-error", "The quiz is temporarily unavailable. Please try again later."));
      setPanel(startPanel, true);
      setPanel(playPanel, false);
      setPanel(resultPanel, false);
    }

    function bindEvents() {
      startButton.addEventListener("click", showPlay);
      retakeButton.addEventListener("click", resetQuiz);
      previousButton.addEventListener("click", function () {
        if (state.currentIndex > 0) {
          state.currentIndex -= 1;
          showQuestion();
        }
      });
      nextButton.addEventListener("click", function () {
        if (state.currentIndex < config.questions.length - 1) {
          state.currentIndex += 1;
          showQuestion();
        }
      });
      submitButton.addEventListener("click", submitQuiz);
      options.addEventListener("click", function (event) {
        var button = event.target.closest("[data-option-id]");
        if (!button) return;
        state.answers[state.currentIndex] = button.getAttribute("data-option-id");
        options.querySelectorAll("[data-option-id]").forEach(function (optionButton) {
          var isSelected = optionButton === button;
          optionButton.classList.toggle("is-selected", isSelected);
          optionButton.setAttribute("aria-checked", isSelected ? "true" : "false");
        });
      });
    }

    fetch(configUrl, { credentials: "same-origin" })
      .then(function (response) {
        if (!response.ok) throw new Error("Quiz configuration unavailable");
        return response.json();
      })
      .then(function (loadedConfig) {
        if (!loadedConfig || !Array.isArray(loadedConfig.questions) || loadedConfig.questions.length !== 5) {
          throw new Error("Invalid quiz configuration");
        }
        config = loadedConfig;
        state.answers = config.questions.map(function () { return null; });
        progressCategory.textContent = config.category;
        bindEvents();
        showStart();
      })
      .catch(showError);
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", initQuiz);
  } else {
    initQuiz();
  }
}());
