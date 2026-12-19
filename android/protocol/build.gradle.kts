plugins { kotlin("jvm") }
dependencies { testImplementation(kotlin("test")) }
tasks.test { useJUnitPlatform(); systemProperty("fixtures", rootDir.resolve("../protocol-fixtures").absolutePath) }
