from app.modules.ingestion.adapters import KeywordTopicClassifier
from app.modules.ingestion.ports import TopicExample as Ex
from app.modules.ingestion.topics import LearnedTopicClassifier

clf = LearnedTopicClassifier(fallback=KeywordTopicClassifier())

LIBRARY = [
    Ex("Дискретна математика", "Графи: ейлерів цикл і гамільтонів шлях. Вершини, ребра, степінь вершини"),
    Ex("Дискретна математика", "Дерева і остовні дерева графа. Алгоритм Краскала, вершини та ребра"),
    Ex("Дискретна математика", "Множини, відношення еквівалентності, булеві функції"),
    Ex("Історія України", "Козацька доба: Хмельниччина, гетьман Богдан Хмельницький, Переяславська рада"),
    Ex("Історія України", "Гетьманщина після Хмельницького, Руїна, гетьман Мазепа і Полтавська битва"),
    Ex("Історія України", "Українська революція 1917 року, Центральна Рада, Грушевський"),
    Ex("ООП", "Інкапсуляція, наслідування, поліморфізм. Класи та об'єкти в Java"),
    Ex("ООП", "Патерни проєктування: стратегія, спостерігач, фабрика. Класи й інтерфейси"),
]


def test_files_into_the_users_own_topic():
    assert clf.classify("Лекція 7. Плоскі графи", "Теорема Ейлера для плоских графів: вершини, ребра, грані", LIBRARY) \
        == "Дискретна математика"
    assert clf.classify("Іван Мазепа", "Гетьман Мазепа, союз зі Швецією і Полтавська битва 1709", LIBRARY) == "Історія України"
    assert clf.classify("Патерн Декоратор", "Ще один патерн проєктування: класи-обгортки, поліморфізм", LIBRARY) == "ООП"


def test_topic_name_in_the_title_is_enough():
    assert clf.classify("Історія України: конспект до іспиту", "", LIBRARY) == "Історія України"


def test_no_guess_when_nothing_fits_or_two_topics_fit():
    assert clf.classify("Рецепт борщу", "Буряк, капуста, картопля, варити годину", LIBRARY) == "Unsorted"
    # equally about graphs and about classes: better Unsorted than the wrong shelf
    assert clf.classify("Графи і класи", "вершини ребра класи інтерфейси", LIBRARY) == "Unsorted"


def test_falls_back_to_fixed_rules():
    assert clf.classify("SQL joins explained", "SQL query database join", LIBRARY) == "Databases"
    assert clf.classify("Big-O", "sorting algorithm complexity", []) == "Algorithms"


def test_unsorted_materials_teach_nothing():
    lib = [Ex("Unsorted", "графи вершини ребра")] * 3
    assert clf.classify("Графи", "вершини ребра", lib) == "Unsorted"


def test_one_shared_word_is_not_enough():
    lib = LIBRARY + [Ex("Англійська", "Present Perfect: приклади і вправи")]
    assert clf.classify("Задачі з фізики", "приклади розв'язання задач з механіки", lib) == "Unsorted"
